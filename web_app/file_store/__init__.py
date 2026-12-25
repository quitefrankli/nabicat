import hashlib
import io
import logging
import mimetypes
import stat
import zipfile
from collections.abc import Iterator
from pathlib import PurePosixPath
from typing import NoReturn

from werkzeug.datastructures import FileStorage
from flask import Blueprint, Response, abort, render_template, request, send_file, redirect, stream_with_context, url_for, flash
import flask_login

from web_app.auth import cur_user
from web_app.blueprint_registration import register_app_name, require_login_blueprint
from web_app.auth import limiter
from web_app.config import ConfigManager
from web_app.encryption.routes import require_unlocked_blueprint
from web_app.file_store.data_interface import DataInterface, FileMetadata, format_file_size
from web_app.file_store.markdown import render_markdown
from web_app.logging_utils import log_event


file_store_api = Blueprint(
    'file_store',
    __name__,
    template_folder='templates',
    static_folder='static',
    url_prefix='/file_store'
)


require_login_blueprint(file_store_api)
require_unlocked_blueprint(file_store_api, 'file_store')
register_app_name(file_store_api, 'File Store')


class _ZipBuffer:
    """Collects a streamed archive's bytes until the response sends them."""

    def __init__(self) -> None:
        self._pending = bytearray()
        self._position = 0

    def write(self, data: bytes) -> int:
        self._pending += data
        self._position += len(data)
        return len(data)

    def tell(self) -> int:
        return self._position

    def flush(self) -> None:
        pass

    def take(self) -> bytes:
        data = bytes(self._pending)
        self._pending.clear()
        return data


def _file_size(file: FileStorage) -> int:
    file.seek(0, 2)
    size = file.tell()
    file.seek(0)
    return size


def _abort_unavailable(event: str, error: Exception, user) -> NoReturn:
    """Answer a request for a missing or invalid path with 404."""
    log_event(
        'file_store', event, level=logging.WARNING, user=user,
        reason='file_unavailable', error_type=type(error).__name__, exc_info=error,
    )
    abort(404)


def _preview_kind(filename: str) -> str | None:
    extension = PurePosixPath(filename).suffix.lower()
    return next((
        kind for kind, extensions in ConfigManager().file_store.preview_extensions.items()
        if extension in extensions
    ), None)


@file_store_api.route('/')
def index():
    user = cur_user()
    data_interface = DataInterface()
    mode = request.args.get('mode', 'list')
    if mode not in ('list', 'grid'):
        mode = 'list'
    path = request.args.get('path', '')
    try:
        directory = data_interface.list_directory(path, user, recent=mode == 'list')
    except ValueError as error:
        _abort_unavailable('file_store.list_rejected', error, user)

    total_used = data_interface.get_total_storage_size(user)
    max_storage = data_interface.quota_bytes(user)
    storage_info = {
        'used_formatted': format_file_size(total_used),
        'max_formatted': format_file_size(max_storage),
        'usage_percent': min(total_used / max_storage * 100, 100) if max_storage > 0 else 0,
        'remaining_formatted': format_file_size(max(0, max_storage - total_used)),
    }

    return render_template(
        "file_store_index.html", directory=directory, current_path=path,
        storage_info=storage_info, mode=mode, thumbnail_config=ConfigManager().file_store,
        image_cache_scope=hashlib.sha256(user.id.encode()).hexdigest(),
        image_cache_name=ConfigManager().cache_service_worker_prefix + ConfigManager().cache_service_worker_version,
        preview_kind=_preview_kind,
    )


@file_store_api.route('/upload', methods=['POST'])
@limiter.limit(
    lambda: ConfigManager().file_store.upload_rate_limit,
    exempt_when=lambda: flask_login.current_user.has_elevated_access(),
)
def upload_file():
    is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    user = cur_user()
    base_path = request.form.get('base_path', '').strip('/')
    files = request.files.getlist('file')
    archive = request.files.get('folder_archive')
    if not files and not archive:
        log_event(
            "file_store", "file_store.upload_rejected",
            level=logging.WARNING, user=user, reason="no_file",
        )
        if is_ajax:
            return {'error': 'No file part'}, 400
        flash('No file part', 'error')
        return redirect(url_for('.index'))
    if files and any(not file.filename for file in files):
        log_event(
            "file_store", "file_store.upload_rejected",
            level=logging.WARNING, user=user, reason="empty_filename",
        )
        if is_ajax:
            return {'error': 'No selected file'}, 400
        flash('No selected file', 'error')
        return redirect(url_for('.index'))
    
    data_interface = DataInterface()
    source = 'archive' if archive else 'files'
    folder_count = 0

    try:
        if archive:
            if files:
                raise ValueError('Upload either files or one folder archive')
            with zipfile.ZipFile(archive.stream) as zip_file:
                entries = zip_file.infolist()
                if len(entries) > ConfigManager().file_store.folder_upload_max_entries:
                    raise ValueError('Too many files in folder archive')
                folders, file_entries = [], []
                for entry in entries:
                    entry_path = entry.filename.rstrip('/')
                    path = data_interface._normalise_path(
                        f'{base_path}/{entry_path}' if base_path else entry_path,
                    )
                    if stat.S_ISLNK(entry.external_attr >> 16):
                        raise ValueError('Folder archive cannot contain links')
                    # zipfile decompresses other methods without bounding their output.
                    if entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                        raise ValueError('Unsupported folder archive compression')
                    if entry.flag_bits & ConfigManager().file_store.zip_encrypted_flag:
                        raise ValueError('Folder archive cannot be encrypted')
                    if entry.is_dir():
                        folders.append(path)
                    else:
                        file_entries.append((entry, path))
                paths = [path for _, path in file_entries]
                total_bytes = sum(entry.file_size for entry, _ in file_entries)
                folder_count = len(folders)
                data_interface.validate_batch_quota(paths, total_bytes, user)
                uploads = [
                    (
                        FileStorage(
                            stream=zip_file.open(entry), filename=entry.filename,
                            content_type=mimetypes.guess_type(entry.filename)[0] or 'application/octet-stream',
                        ),
                        path,
                    )
                    for entry, path in file_entries
                ]
                data_interface.save_files(uploads, folders, user)
        else:
            paths = [file.filename for file in files]
            total_bytes = sum(_file_size(file) for file in files)
            data_interface.validate_batch_quota(paths, total_bytes, user)
            data_interface.save_files([(file, file.filename) for file in files], [], user)
    except (ValueError, zipfile.BadZipFile) as error:
        log_event(
            "file_store", "file_store.upload_rejected",
            level=logging.WARNING, user=user, reason="invalid_upload",
            source=source, error_type=type(error).__name__,
        )
        if is_ajax:
            return {'error': str(error)}, 413
        flash(f'Upload failed: {error}', 'error')
        return redirect(url_for('.index'))
    except Exception:
        log_event(
            "file_store", "file_store.upload_failed",
            level=logging.ERROR, user=user, source=source, exc_info=True,
        )
        raise

    log_event(
        "file_store", "file_store.upload", user=user, bytes=total_bytes,
        files=len(paths), folders=folder_count, source=source,
    )

    if is_ajax:
        return {'ok': True}, 200

    flash('File uploaded successfully!', 'success')
    return redirect(url_for('.index'))


def _send_blob(data_interface: DataInterface, file: FileMetadata, filename: str, **kwargs) -> Response:
    """Send a file's contents, honouring byte ranges whether or not it is stored sealed.

    send_file only knows the size of in-memory streams, so take it from metadata.
    """
    response = send_file(
        data_interface.open_blob(file), download_name=PurePosixPath(filename).name, conditional=False, **kwargs,
    )
    response.content_length = file.size
    return response.make_conditional(request, accept_ranges=True, complete_length=file.size)


@file_store_api.route('/download/<path:filename>')
def download_file(filename: str):
    user = cur_user()
    data_interface = DataInterface()
    try:
        file = data_interface.get_file(filename, user)
    except (FileNotFoundError, ValueError) as error:
        _abort_unavailable('file_store.download_rejected', error, user)
    _check_image_cache_request(str(file.blob_id), user)
    log_event(
        "file_store", "file_store.download",
        user=user, bytes=file.size,
    )
    response = _send_blob(data_interface, file, filename, as_attachment=True)

    response.cache_control.private = True
    response.cache_control.no_store = True

    return response


@file_store_api.route('/preview/<path:filename>')
def preview_file(filename: str):
    user = cur_user()
    data_interface = DataInterface()
    try:
        file = data_interface.get_file(filename, user)
    except (FileNotFoundError, ValueError) as error:
        _abort_unavailable('file_store.preview_rejected', error, user)
    kind = _preview_kind(filename)
    if kind is None:
        abort(415)

    if kind in ('text', 'markdown'):
        limit = ConfigManager().file_store.text_preview_max_bytes
        with data_interface.open_blob(file) as source:
            content = source.read(limit + 1)
        truncated = len(content) > limit
        text = content[:limit].decode('utf-8-sig', errors='replace')
        if kind == 'markdown':
            response = Response(render_markdown(text), mimetype='text/html')
        else:
            response = Response(text, mimetype='text/plain')
        response.headers['X-Preview-Truncated'] = str(truncated).lower()
        response.headers.set('Content-Disposition', 'inline', filename=PurePosixPath(filename).name)
        response.headers['Content-Security-Policy'] = "default-src 'none'; sandbox"
    else:
        mimetype = 'application/pdf' if kind == 'pdf' else mimetypes.guess_type(filename)[0]
        response = _send_blob(data_interface, file, filename, mimetype=mimetype, as_attachment=False)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.cache_control.private = True
    response.cache_control.no_store = True
    return response


@file_store_api.route('/download-folder/<path:folder_path>')
def download_folder(folder_path: str):
    user = cur_user()
    data_interface = DataInterface()
    try:
        files = data_interface.get_folder_files(folder_path, user)
    except (FileNotFoundError, ValueError) as error:
        _abort_unavailable('file_store.download_folder_rejected', error, user)
    log_event(
        "file_store", "file_store.download_folder",
        user=user, bytes=sum(file.size for _, file in files),
        files=len(files),
    )

    def stream_zip() -> Iterator[bytes]:
        buffer = _ZipBuffer()
        try:
            with zipfile.ZipFile(buffer, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
                for archive_path, file in files:
                    with data_interface.open_blob(file) as source, \
                            archive.open(archive_path, 'w', force_zip64=True) as target:
                        while chunk := source.read(ConfigManager().file_store.archive_stream_chunk_bytes):
                            target.write(chunk)
                            if data := buffer.take():
                                yield data
            yield buffer.take()
        except Exception as error:
            log_event(
                "file_store", "file_store.download_folder_failed", level=logging.ERROR,
                user=user, exc_info=error, error_type=type(error).__name__,
            )
            raise

    filename = f'{PurePosixPath(folder_path).name}.zip'
    response = Response(stream_with_context(stream_zip()), mimetype='application/zip')
    response.headers.set('Content-Disposition', 'attachment', filename=filename)
    response.cache_control.private = True
    response.cache_control.no_store = True
    return response


@file_store_api.route('/thumbnail/<path:filename>')
@limiter.limit(lambda: ConfigManager().file_store.thumbnail_rate_limit)
def thumbnail(filename: str):
    """Serve a thumbnail for an image file."""
    thumbnail = DataInterface().get_thumbnail_for_file(filename, cur_user())

    if thumbnail is None:
        flash('Thumbnail not available', 'error')
        return redirect(url_for('.index'))

    blob_id, image = thumbnail
    _check_image_cache_request(str(blob_id), cur_user())

    response = send_file(io.BytesIO(image), mimetype='image/jpeg')

    response.cache_control.private = True
    response.cache_control.no_store = True

    return response


def _check_image_cache_request(blob_id: str, user) -> None:
    """Never store replacement bytes under an obsolete listing's cache key."""
    version = request.args.get('v')
    scope = request.args.get('cache_user')
    if scope is not None and scope != hashlib.sha256(user.id.encode()).hexdigest():
        abort(403)
    if version is not None and version != f'{blob_id}.{ConfigManager().file_store.image_cache_version}':
        abort(409)


@file_store_api.route('/files_list')
def files_list():
    files = DataInterface().list_files(cur_user())
    return {'files': files}


@file_store_api.route('/delete/<path:filename>', methods=['POST'])
def delete_file(filename):
    user = cur_user()
    try:
        DataInterface().delete_file(filename, user)
    except (FileNotFoundError, ValueError) as error:
        log_event(
            "file_store", "file_store.delete_missing",
            level=logging.WARNING, user=user, error_type=type(error).__name__, exc_info=error,
        )
        flash('File not found or could not be deleted.', 'error')
        return redirect(url_for('.index'))
    log_event("file_store", "file_store.delete", user=user)
    flash('File deleted successfully!', 'success')

    return redirect(url_for('.index'))


@file_store_api.route('/folder', methods=['POST'])
def create_folder():
    user = cur_user()
    parent = request.form.get('parent', '').strip('/')
    name = request.form.get('path', '').strip('/')
    path = f'{parent}/{name}' if parent else name
    try:
        DataInterface().create_folder(path, user)
    except ValueError as error:
        log_event(
            "file_store", "file_store.folder_create_rejected",
            level=logging.WARNING, user=user,
            reason="invalid_path", error_type=type(error).__name__,
        )
        flash(str(error), 'error')
    else:
        log_event("file_store", "file_store.folder_create", user=user)
    return redirect(url_for('.index', path=request.form.get('parent', '')))


@file_store_api.route('/rename', methods=['POST'])
def rename_file():
    user = cur_user()
    source = request.form.get('source', '')
    name = request.form.get('name', '')
    try:
        DataInterface().rename_file(source, name, user)
    except (ValueError, FileNotFoundError) as error:
        log_event(
            "file_store", "file_store.rename_rejected",
            level=logging.WARNING, user=user, reason="invalid_rename",
            error_type=type(error).__name__, exc_info=True,
        )
        flash(str(error), 'error')
    else:
        log_event("file_store", "file_store.rename", user=user)
        flash('File renamed successfully!', 'success')
    return redirect(url_for('.index', path=request.form.get('parent', ''), mode='list'))


@file_store_api.route('/move-selected', methods=['POST'])
def move_selected():
    user = cur_user()
    paths = request.form.getlist('paths')
    destination = request.form.get('destination', '')
    try:
        DataInterface().move_paths(paths, destination, user)
    except (ValueError, FileNotFoundError) as error:
        log_event(
            "file_store", "file_store.bulk_move_rejected",
            level=logging.WARNING, user=user,
            files=len(paths), reason="invalid_move",
            error_type=type(error).__name__,
        )
        flash(str(error), 'error')
    else:
        log_event(
            "file_store", "file_store.bulk_move",
            user=user, files=len(paths),
        )
        flash(f'Moved {len(paths)} item(s) successfully!', 'success')
    return redirect(url_for('.index', path=request.form.get('parent', ''), mode='list'))


@file_store_api.route('/delete-selected', methods=['POST'])
def delete_selected():
    user = cur_user()
    paths = request.form.getlist('paths')
    try:
        DataInterface().delete_paths(paths, user)
    except (ValueError, FileNotFoundError) as error:
        log_event(
            "file_store", "file_store.bulk_delete_rejected",
            level=logging.WARNING, user=user, files=len(paths),
            reason="invalid_delete", error_type=type(error).__name__,
        )
        flash(str(error), 'error')
    else:
        log_event(
            "file_store", "file_store.bulk_delete",
            user=user, files=len(paths),
        )
        flash(f'Deleted {len(paths)} item(s) successfully!', 'success')
    return redirect(url_for('.index', path=request.form.get('parent', ''), mode='list'))


@file_store_api.route('/delete_all', methods=['POST'])
def delete_all_files():
    user = cur_user()
    data_interface = DataInterface()
    # One transaction: clear the user's entries in a single locked read-modify-
    # write rather than N racy cycles.
    with data_interface.edit_metadata() as metadata:
        user_metadata = metadata.users.get(user.id)
        file_count = len(user_metadata.files) if user_metadata else 0
        if user_metadata:
            user_metadata.files = []
            user_metadata.folders = []
            data_interface._cleanup_unreferenced(metadata)

    log_event(
        "file_store", "file_store.delete_all",
        user=user, files=file_count,
    )
    flash('All files deleted successfully!', 'success')
    return redirect(url_for('.index'))
