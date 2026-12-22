import io
import logging
import os
import secrets
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import BinaryIO, List, Optional

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field
from werkzeug.datastructures import FileStorage

from web_app.data_interface import DataClass, DataInterface as BaseDataInterface, OrphanScan
from web_app.config import ConfigManager
from web_app.encryption import client as encryption_client
from web_app.encryption.cipher import is_sealed
from web_app.encryption.errors import EncryptedDataIntegrityError
from web_app.users import User
from web_app.logging_utils import log_event


def format_file_size(size_bytes: int) -> str:
    """Convert bytes to human readable format"""
    for unit in ['B', 'KB', 'MB', 'GB']:
        if size_bytes < 1024.0:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.1f} TB"


class FileMetadata(BaseModel):
    # A random ID naming the stored blob. Blobs are never shared between uploads,
    # so no upload can be pointed at someone else's content. Stored as "crc"
    # because IDs used to be content checksums; old IDs remain valid.
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    blob_id: int = Field(alias="crc")
    original_name: str  # First uploaded name (for reference)
    size: int
    upload_date: str  # ISO format datetime string
    mime_type: str = 'application/octet-stream'
    encrypted: bool = False  # the blob on disk is sealed; read it through open_blob


class UserFileEntry(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    blob_id: int = Field(alias="crc")
    original_name: str  # User's name for this file
    path: str = ""
    uploaded_at: str = ""


class UserMetadata(BaseModel):
    user_id: str
    files: list[UserFileEntry] = []
    folders: list[str] = []


class Metadata(BaseModel):
    users: dict[str, UserMetadata] = {}
    files: dict[int, FileMetadata] = {}


@dataclass
class _SpooledUpload:
    """An upload written to a temp file in files/, sealed if it is small enough."""

    temp_path: Path
    blob_id: int
    size: int
    encrypted: bool


class DataInterface(BaseDataInterface):
    """Data interface for file storage operations."""

    data_class = DataClass.ENCRYPTED

    def __init__(self) -> None:
        super().__init__()
        self.data_sub_dirname = "file_store"
        self.file_store_dir = ConfigManager().save_data_path / self.data_sub_dirname
        self.files_dir = self.file_store_dir / "files"
        self.thumbnails_dir = self.file_store_dir / "thumbnails"
        self.metadata_file = self.file_store_dir / "metadata.json"

    def get_metadata(self) -> Metadata:
        """Read-only load. For mutations use edit_metadata() so the write is locked."""
        return self.load_model(self.metadata_file, Metadata) or Metadata()

    def _save_metadata(self, metadata: Metadata) -> None:
        """Internal whole-model write used only for non-RMW initialization."""
        self._save_model(self.metadata_file, metadata)

    def edit_metadata(self):
        """Transactional edit of the shared file_store metadata blob.

        `with di.edit_metadata() as metadata: ...` — locks the file, loads fresh,
        saves on clean exit (only if changed). The blob is global (all users),
        so this is a global lock. Do NOT stream large uploads inside the block;
        stream to a temp file first (see _stream_upload), then edit_metadata().
        """
        return self.edit_model(self.metadata_file, Metadata)

    def store_directory(self) -> Path:
        return self.file_store_dir

    @staticmethod
    def _normalise_path(path: str, *, allow_root: bool = False) -> str:
        path = path.replace('\\', '/')
        if allow_root and path in ('', '.'):
            return ''
        candidate = PurePosixPath(path)
        if candidate.is_absolute() or not path or any(part in ('', '.', '..') for part in candidate.parts):
            raise ValueError('Invalid file path')
        return candidate.as_posix()

    @staticmethod
    def _check_new_path(path: str) -> None:
        """Bound a path about to be stored; reads and deletes accept any existing path."""
        config = ConfigManager().file_store
        if len(path) > config.path_max_chars:
            raise ValueError(f'Path is too long (max {config.path_max_chars} characters)')
        if path.count('/') >= config.path_max_depth:
            raise ValueError(f'Too many nested folders (max {config.path_max_depth} levels)')

    @staticmethod
    def _check_entry_limit(user_metadata: UserMetadata) -> None:
        limit = ConfigManager().file_store.user_max_entries
        if len(user_metadata.files) + len(user_metadata.folders) > limit:
            raise ValueError(f'Too many files and folders (max {limit})')

    @staticmethod
    def _is_within(path: str, root: str) -> bool:
        return path == root or path.startswith(f'{root}/')

    @staticmethod
    def _entry_path(entry: UserFileEntry) -> str:
        return entry.path or entry.original_name

    def _user_metadata(self, metadata: Metadata, user: User) -> UserMetadata:
        return metadata.users.setdefault(user.id, UserMetadata(user_id=user.id))

    @staticmethod
    def _parent_folders(path: str) -> list[str]:
        parents = []
        parent = PurePosixPath(path).parent
        while parent != PurePosixPath('.'):
            parents.append(parent.as_posix())
            parent = parent.parent
        return list(reversed(parents))

    def _ensure_parent_folders(self, user_metadata: UserMetadata, path: str) -> None:
        for folder in self._parent_folders(path):
            if folder not in user_metadata.folders:
                user_metadata.folders.append(folder)

    def _folder_paths(self, user_metadata: UserMetadata) -> set[str]:
        folders = set(user_metadata.folders)
        for entry in user_metadata.files:
            folders.update(self._parent_folders(self._entry_path(entry)))
        return folders

    def _normalise_batch_paths(self, paths: list[str]) -> list[str]:
        normalised = list(dict.fromkeys(self._normalise_path(path) for path in paths if path.strip()))
        if not normalised:
            raise ValueError('Select at least one item')
        return [
            path for path in normalised
            if not any(path.startswith(f'{parent}/') for parent in normalised if parent != path)
        ]

    def _cleanup_unreferenced(self, metadata: Metadata) -> None:
        referenced = {
            entry.blob_id
            for user_metadata in metadata.users.values()
            for entry in user_metadata.files
        }
        for blob_id in set(metadata.files) - referenced:
            self.atomic_delete(self._blob_path(blob_id))
            self.atomic_delete(self.get_thumbnail_path(blob_id))
            metadata.files.pop(blob_id, None)

    def get_user_metadata(self, user: User) -> UserMetadata:
        """Get user metadata, creates new if doesn't exist."""
        metadata = self.get_metadata()
        if user.id not in metadata.users:
            metadata.users[user.id] = UserMetadata(user_id=user.id)
        return metadata.users[user.id]

    def _stream_upload(self, file_storage: FileStorage) -> _SpooledUpload:
        """Spool an upload to a temp file in files/, sealing it if it is small enough.

        A small upload is buffered in memory and only its sealed form reaches
        disk; a larger one is streamed to disk in plaintext. Kept OUTSIDE the
        metadata lock: streaming a large file can take longer than the lock's
        auto-expiry timeout, and it touches only a unique temp file, so it needs
        no serialization.
        """
        self.files_dir.mkdir(parents=True, exist_ok=True)
        config = ConfigManager().file_store
        blob_id = secrets.randbits(config.blob_id_bits)
        file_size = 0
        buffer: bytearray | None = bytearray()
        with tempfile.NamedTemporaryFile(dir=self.files_dir, delete=False) as temp_file:
            temp_path = Path(temp_file.name)
            try:
                while chunk := file_storage.stream.read(config.upload_stream_chunk_bytes):
                    file_size += len(chunk)
                    if buffer is None:
                        temp_file.write(chunk)
                        continue
                    buffer += chunk
                    if len(buffer) > config.encrypted_file_max_bytes:
                        temp_file.write(buffer)
                        buffer = None
                if buffer is not None:
                    temp_file.write(encryption_client.encrypt(self._blob_label(blob_id), bytes(buffer)))
            except Exception:
                temp_path.unlink(missing_ok=True)
                raise
        return _SpooledUpload(temp_path, blob_id, file_size, encrypted=buffer is not None)

    def save_file(self, file_storage: FileStorage, user: User, relative_path: str | None = None) -> int:
        """Save a file and return its blob ID."""
        upload = self._stream_upload(file_storage)
        try:
            with self.edit_metadata() as metadata:
                blob_id = self._save_file_metadata(file_storage, user, relative_path, upload, metadata)
                self._cleanup_unreferenced(metadata)
            return blob_id
        finally:
            # Sweep the temp file if os.replace did not consume it.
            upload.temp_path.unlink(missing_ok=True)

    def _save_file_metadata(self, file_storage, user, relative_path, upload: _SpooledUpload, metadata):
        blob_id = upload.blob_id
        user_metadata = self._user_metadata(metadata, user)
        stored_path = self._normalise_path(relative_path or file_storage.filename)
        existing_entry = next(
            (entry for entry in user_metadata.files if self._entry_path(entry) == stored_path),
            None,
        )

        if blob_id in metadata.files:
            # Random 63-bit IDs make this practically impossible; never overwrite a blob.
            raise RuntimeError('Blob ID already in use')
        file_path = self._blob_path(blob_id)
        os.replace(upload.temp_path, file_path)
        file_path.chmod(ConfigManager().app_data_file_mode)
        mime_type = file_storage.content_type or ''
        if not 0 < len(mime_type) <= ConfigManager().file_store.mime_type_max_chars:
            mime_type = 'application/octet-stream'
        metadata.files[blob_id] = FileMetadata(
            blob_id=blob_id,
            original_name=PurePosixPath(stored_path).name,
            size=upload.size,
            upload_date=datetime.now().isoformat(),
            mime_type=mime_type,
            encrypted=upload.encrypted,
        )

        # A replaced file's old blob is removed by the caller's _cleanup_unreferenced.
        if existing_entry:
            user_metadata.files.remove(existing_entry)

        # Add to user's file list for new user content entry.
        user_file_entry = UserFileEntry(
            blob_id=blob_id,
            original_name=PurePosixPath(stored_path).name,
            path=stored_path,
            uploaded_at=datetime.now().isoformat(),
        )
        user_metadata.files.append(user_file_entry)
        self._ensure_parent_folders(user_metadata, stored_path)
        return blob_id

    def save_files(
        self,
        uploads: list[tuple[FileStorage, str]],
        folders: list[str],
        user: User,
    ) -> int:
        """Atomically save a validated batch and return its total uploaded bytes."""
        if len(uploads) > ConfigManager().file_store.folder_upload_max_entries:
            raise ValueError('Too many files in folder upload')
        paths = [self._normalise_path(path) for _, path in uploads]
        if len(paths) != len(set(paths)):
            raise ValueError('Folder upload contains duplicate paths')
        folders = [self._normalise_path(folder) for folder in folders]
        for path in (*paths, *folders):
            self._check_new_path(path)

        # Stream every upload to a temp file OUTSIDE the metadata lock (slow,
        # and can exceed the lock timeout). Then hold the lock only for the
        # fast validation + metadata mutation + renames.
        streamed: list[tuple[_SpooledUpload, FileStorage, str]] = []
        try:
            for file_storage, path in uploads:
                streamed.append((self._stream_upload(file_storage), file_storage, path))
            total_size = sum(upload.size for upload, _, _ in streamed)
            with self.edit_metadata() as metadata:
                original_blob_ids = set(metadata.files)
                self.validate_batch_quota(
                    paths, total_size, user, metadata=metadata,
                )
                user_metadata = self._user_metadata(metadata, user)
                existing_paths = {self._entry_path(entry) for entry in user_metadata.files}
                required_folders = {
                    parent
                    for path in paths
                    for parent in self._parent_folders(path)
                }
                required_folders.update(folders)
                if required_folders & set(paths) or (required_folders & existing_paths) - set(paths):
                    raise ValueError('A file conflicts with a folder path')
                if any(
                    path in user_metadata.folders or any(folder.startswith(f'{path}/') for folder in user_metadata.folders)
                    for path in paths
                ):
                    raise ValueError('A folder conflicts with a file path')
                for folder in folders:
                    self._ensure_parent_folders(user_metadata, folder)
                    if folder not in user_metadata.folders:
                        user_metadata.folders.append(folder)
                try:
                    for upload, file_storage, path in streamed:
                        self._save_file_metadata(file_storage, user, path, upload, metadata)
                    self._check_entry_limit(user_metadata)
                    self._cleanup_unreferenced(metadata)
                except Exception:
                    # Roll back files written to disk this call; edit_metadata
                    # discards the in-memory metadata changes on the raise.
                    for blob_id in set(metadata.files) - original_blob_ids:
                        self.atomic_delete(self._blob_path(blob_id))
                        self.atomic_delete(self.get_thumbnail_path(blob_id))
                    raise
        finally:
            # Sweep temp files that os.replace did not consume because a stream or the batch failed.
            for upload, _, _ in streamed:
                upload.temp_path.unlink(missing_ok=True)
        return total_size

    def get_folder_files(self, path: str, user: User) -> list[tuple[str, FileMetadata]]:
        """A folder's files as (path, metadata); read their contents with open_blob."""
        folder_path = self._normalise_path(path)
        metadata = self.get_metadata()
        user_metadata = metadata.users.get(user.id)
        if not user_metadata:
            raise FileNotFoundError('Folder not found')
        prefix = f'{folder_path}/'
        files = [
            (entry_path, metadata.files[entry.blob_id])
            for entry in user_metadata.files
            if (entry_path := self._entry_path(entry)).startswith(prefix)
        ]
        if not files and folder_path not in user_metadata.folders:
            raise FileNotFoundError('Folder not found')
        return files

    def get_file(self, filename: str, user: User) -> FileMetadata:
        """Look up a user's file by path; read its contents with open_blob."""
        target_path = self._normalise_path(filename)
        metadata = self.get_metadata()
        user_metadata = metadata.users.get(user.id)

        if not user_metadata:
            raise FileNotFoundError('File not found')

        for user_file in user_metadata.files:
            if self._entry_path(user_file) == target_path:
                return metadata.files[user_file.blob_id]

        raise FileNotFoundError('File not found')

    def open_blob(self, file: FileMetadata) -> BinaryIO:
        """Open a file's original contents, decrypting it if it is stored sealed."""
        path = self._blob_path(file.blob_id)
        if not file.encrypted:
            return path.open('rb')
        return io.BytesIO(encryption_client.decrypt(self._blob_label(file.blob_id), path.read_bytes()))

    def _blob_path(self, blob_id: int) -> Path:
        return self.files_dir / str(blob_id)

    def _blob_label(self, blob_id: int) -> str:
        return self.store_label(self._blob_path(blob_id))

    def delete_file(self, filename: str, user: User) -> None:
        """Delete a file from the user's storage."""
        target_path = self._normalise_path(filename)
        with self.edit_metadata() as metadata:
            user_metadata = metadata.users.get(user.id)
            entry = next(
                (entry for entry in user_metadata.files if self._entry_path(entry) == target_path),
                None,
            ) if user_metadata else None
            if entry is None:
                raise FileNotFoundError('File not found')
            user_metadata.files.remove(entry)
            self._cleanup_unreferenced(metadata)

    def delete_paths(self, paths: list[str], user: User) -> None:
        """Delete multiple files or folders in one metadata update."""
        target_paths = self._normalise_batch_paths(paths)
        with self.edit_metadata() as metadata:
            user_metadata = metadata.users.get(user.id)
            if not user_metadata:
                raise FileNotFoundError('Selected items were not found')

            folder_paths = self._folder_paths(user_metadata)
            for target_path in target_paths:
                exists = target_path in folder_paths or any(
                    self._entry_path(entry) == target_path for entry in user_metadata.files
                )
                if not exists:
                    raise FileNotFoundError('Selected items were not found')

            user_metadata.files = [
                entry for entry in user_metadata.files
                if not any(self._is_within(self._entry_path(entry), target) for target in target_paths)
            ]
            user_metadata.folders = [
                folder for folder in user_metadata.folders
                if not any(self._is_within(folder, target) for target in target_paths)
            ]
            self._cleanup_unreferenced(metadata)

    def create_folder(self, path: str, user: User) -> None:
        folder_path = self._normalise_path(path)
        self._check_new_path(folder_path)
        with self.edit_metadata() as metadata:
            user_metadata = self._user_metadata(metadata, user)
            if any(self._entry_path(entry) == folder_path for entry in user_metadata.files):
                raise ValueError('A file already exists at this path')
            self._ensure_parent_folders(user_metadata, folder_path)
            if folder_path not in user_metadata.folders:
                user_metadata.folders.append(folder_path)
            self._check_entry_limit(user_metadata)

    def list_directory(
        self, path: str, user: User, *, recent: bool = False
    ) -> dict[str, list[dict]]:
        directory = self._normalise_path(path, allow_root=True)
        metadata = self.get_metadata()
        user_metadata = metadata.users.get(user.id)
        if not user_metadata:
            return {'folders': [], 'files': []}
        prefix = f'{directory}/' if directory else ''
        folders = set(user_metadata.folders)
        for entry in user_metadata.files:
            entry_path = self._entry_path(entry)
            if '/' in entry_path:
                folders.update(self._parent_folders(entry_path))
        direct_folders = sorted(
            [
                {'name': folder[len(prefix):], 'path': folder}
                for folder in folders
                if folder.startswith(prefix) and '/' not in folder[len(prefix):]
            ],
            key=lambda item: item['name'].lower(),
        )
        files = []
        for entry in user_metadata.files:
            entry_path = self._entry_path(entry)
            if not entry_path.startswith(prefix) or '/' in entry_path[len(prefix):]:
                continue
            file_meta = metadata.files.get(entry.blob_id)
            if file_meta:
                files.append({
                    'name': entry_path[len(prefix):], 'path': entry_path, 'size': file_meta.size,
                    'size_formatted': format_file_size(file_meta.size), 'mime_type': file_meta.mime_type,
                    'blob_id': entry.blob_id,
                })
        result = {
            'folders': direct_folders,
            'files': sorted(files, key=lambda item: item['name'].lower()),
        }
        if not recent:
            return result

        upload_times = {
            self._entry_path(entry): datetime.fromisoformat(
                entry.uploaded_at or metadata.files[entry.blob_id].upload_date
            ).timestamp()
            for entry in user_metadata.files
            if entry.blob_id in metadata.files
        }
        items = []
        for folder in direct_folders:
            folder_prefix = f"{folder['path']}/"
            modified = max(
                (uploaded for entry_path, uploaded in upload_times.items() if entry_path.startswith(folder_prefix)),
                default=float('-inf'),
            )
            items.append({**folder, 'kind': 'folder', '_modified': modified})
        for file in result['files']:
            items.append({
                **file,
                'kind': 'file',
                '_modified': upload_times.get(file['path'], float('-inf')),
            })
        result['items'] = sorted(
            items,
            key=lambda item: (-item['_modified'], item['name'].lower()),
        )
        return result

    def rename_file(self, source: str, name: str, user: User) -> None:
        """Rename a user's file within its folder without changing its stored content."""
        source_path = self._normalise_path(source)
        if not name.strip() or name in ('.', '..') or any(
            character in name for character in ('/', '\\', '\x00', '\r', '\n')
        ):
            raise ValueError('Enter a file name without path separators or control characters')
        destination = str(PurePosixPath(source_path).with_name(name))
        self._check_new_path(destination)
        with self.edit_metadata() as metadata:
            user_metadata = self._user_metadata(metadata, user)
            entries = {self._entry_path(entry): entry for entry in user_metadata.files}
            if source_path not in entries:
                raise FileNotFoundError('File not found')
            if destination == source_path:
                return
            if destination in entries or destination in self._folder_paths(user_metadata):
                raise ValueError('Destination already exists')
            entry = entries[source_path]
            entry.path = destination
            entry.original_name = PurePosixPath(destination).name
            self._ensure_parent_folders(user_metadata, destination)

    def move_paths(self, paths: list[str], destination: str, user: User) -> None:
        """Move multiple files or folders into one destination folder atomically."""
        source_paths = self._normalise_batch_paths(paths)
        destination_path = self._normalise_path(destination, allow_root=True)
        with self.edit_metadata() as metadata:
            self._move_paths_locked(metadata, source_paths, destination_path, user)

    def _move_paths_locked(self, metadata: Metadata, source_paths: list[str], destination_path: str, user: User) -> None:
        user_metadata = metadata.users.get(user.id)
        if not user_metadata:
            raise FileNotFoundError('Selected items were not found')

        file_paths = {self._entry_path(entry) for entry in user_metadata.files}
        folder_paths = self._folder_paths(user_metadata)
        for source_path in source_paths:
            # folder_paths includes the parents of every file.
            if source_path not in file_paths and source_path not in folder_paths:
                raise FileNotFoundError('Selected items were not found')
            if source_path in folder_paths and self._is_within(destination_path, source_path):
                raise ValueError('Invalid destination')

        if any(self._is_within(destination_path, file_path) for file_path in file_paths):
            raise ValueError('Destination must be a folder')

        destinations = {
            source_path: (
                f'{destination_path}/{PurePosixPath(source_path).name}'
                if destination_path else PurePosixPath(source_path).name
            )
            for source_path in source_paths
        }
        if len(set(destinations.values())) != len(destinations):
            raise ValueError('Destination already exists')
        if any(destinations[source_path] == source_path for source_path in source_paths):
            raise ValueError('Invalid destination')

        affected_files = {
            file_path for file_path in file_paths
            if any(self._is_within(file_path, source_path) for source_path in source_paths)
        }
        affected_folders = {
            folder_path for folder_path in folder_paths
            if any(self._is_within(folder_path, source_path) for source_path in source_paths)
        }
        unaffected_paths = (file_paths | folder_paths) - affected_files - affected_folders
        projected_paths = set()
        for source_path, target_path in destinations.items():
            for file_path in affected_files | affected_folders:
                if self._is_within(file_path, source_path):
                    projected_path = target_path + file_path[len(source_path):]
                    self._check_new_path(projected_path)
                    if projected_path in unaffected_paths or projected_path in projected_paths:
                        raise ValueError('Destination already exists')
                    projected_paths.add(projected_path)

        for entry in user_metadata.files:
            current_path = self._entry_path(entry)
            for source_path, target_path in destinations.items():
                if self._is_within(current_path, source_path):
                    entry.path = target_path + current_path[len(source_path):]
                    entry.original_name = PurePosixPath(entry.path).name
                    break

        updated_folders = [folder for folder in user_metadata.folders if folder not in affected_folders]
        updated_folders.extend(
            target_path + folder_path[len(source_path):]
            for source_path, target_path in destinations.items()
            for folder_path in affected_folders
            if self._is_within(folder_path, source_path)
        )
        if destination_path:
            updated_folders.append(destination_path)
        user_metadata.folders = list(dict.fromkeys(updated_folders))
        self._ensure_parent_folders(user_metadata, destination_path)
        self._check_entry_limit(user_metadata)

    def list_files(self, user: User) -> List[str]:
        """Get list of filenames for a user."""
        metadata = self.get_metadata()
        user_metadata = metadata.users.get(user.id)

        if not user_metadata:
            return []

        return [self._entry_path(user_file) for user_file in user_metadata.files]

    def list_files_with_metadata(self, user: User) -> List[dict]:
        """Get list of files with their metadata (size, upload date)."""
        metadata = self.get_metadata()
        user_metadata = metadata.users.get(user.id)

        if not user_metadata:
            return []

        files = []
        for user_file in user_metadata.files:
            file_meta = metadata.files.get(user_file.blob_id)
            if file_meta:
                upload_date = datetime.fromisoformat(user_file.uploaded_at or file_meta.upload_date)
                files.append({
                    'name': self._entry_path(user_file),
                    'size': file_meta.size,
                    'size_formatted': format_file_size(file_meta.size),
                    'modified': upload_date,
                    'modified_formatted': upload_date.strftime('%Y-%m-%d %H:%M'),
                    'blob_id': file_meta.blob_id,
                    'mime_type': file_meta.mime_type
                })

        # Sort by upload date descending (newest first)
        files.sort(key=lambda x: x['modified'], reverse=True)
        return files

    def get_total_storage_size(self, user: User) -> int:
        """Get total storage size used by a user in bytes."""
        metadata = self.get_metadata()
        user_metadata = metadata.users.get(user.id)

        if not user_metadata:
            return 0

        total_size = 0
        for user_file in user_metadata.files:
            file_meta = metadata.files.get(user_file.blob_id)
            if file_meta:
                total_size += file_meta.size

        return total_size

    @staticmethod
    def quota_bytes(user: User) -> int:
        config = ConfigManager().file_store
        return config.admin_quota_bytes if user.has_elevated_access() else config.non_admin_quota_bytes

    def validate_batch_quota(
        self, paths: list[str], incoming_size: int, user: User,
        *, metadata: Metadata | None = None,
    ) -> None:
        if metadata is None:
            metadata = self.get_metadata()
        user_metadata = metadata.users.get(user.id)
        replaced_size = 0
        current_size = 0
        if user_metadata:
            replacing = {self._normalise_path(path) for path in paths}
            for entry in user_metadata.files:
                if file_meta := metadata.files.get(entry.blob_id):
                    current_size += file_meta.size
                    if self._entry_path(entry) in replacing:
                        replaced_size += file_meta.size
        max_storage = self.quota_bytes(user)
        final_size = current_size - replaced_size + incoming_size
        if final_size > max_storage:
            raise ValueError(f'Upload exceeds the {format_file_size(max_storage)} storage limit')

    def get_thumbnail_path(self, blob_id: int) -> Path:
        """Get the path to a thumbnail file; its contents are always sealed."""
        return self.thumbnails_dir / f"{blob_id}.jpg"

    def _read_thumbnail(self, blob_id: int) -> Optional[bytes]:
        """A stored thumbnail's JPEG bytes, or None if it is missing or not yet sealed."""
        path = self.get_thumbnail_path(blob_id)
        if not path.exists():
            return None
        data = path.read_bytes()
        if not is_sealed(data):
            return None  # from before thumbnails were encrypted; regenerate it
        return encryption_client.decrypt(self.store_label(path), data)

    @staticmethod
    def _thumbnail_formats() -> list[str]:
        """The allowed formats this Pillow can open; HEIF depends on an optional plugin."""
        Image.init()
        return [name for name in ConfigManager().file_store.thumbnail_formats if name in Image.OPEN]

    def create_thumbnail(self, file: FileMetadata) -> Optional[bytes]:
        """Create and store a sealed thumbnail for an image file, returning its JPEG bytes."""
        if not self._blob_path(file.blob_id).exists():
            return None

        config = ConfigManager().file_store
        max_size = (config.thumbnail_max_px, config.thumbnail_max_px)
        # Outside the try: a locked server or a tampered file must not read as "not an image".
        with self.open_blob(file) as source:
            try:
                with Image.open(source, formats=self._thumbnail_formats()) as img:
                    # JPEGs can be decoded at a reduced size, so this comes before the check.
                    img.draft('RGB', max_size)
                    if img.width * img.height > config.thumbnail_max_image_pixels:
                        log_event(
                            "file_store", "file_store.thumbnail_rejected",
                            level=logging.WARNING, blob_id=file.blob_id, reason="too_many_pixels",
                        )
                        return None
                    mode = 'RGBA' if img.mode in ('RGBA', 'LA', 'P') else 'RGB'
                    thumbnail_image = img if img.mode == mode else img.convert(mode)
                    thumbnail_image.thumbnail(max_size, Image.Resampling.LANCZOS)
                    if mode == 'RGBA':
                        background = Image.new('RGB', thumbnail_image.size, (255, 255, 255))
                        background.paste(thumbnail_image, mask=thumbnail_image.getchannel('A'))
                        thumbnail_image = background
                    output = io.BytesIO()
                    thumbnail_image.save(output, 'JPEG', quality=config.thumbnail_jpeg_quality, optimize=True)
            except Exception as e:
                log_event(
                    "file_store", "file_store.thumbnail_create_failed",
                    level=logging.ERROR, blob_id=file.blob_id, exc_info=e,
                    error_type=type(e).__name__,
                )
                return None

        thumbnail = output.getvalue()
        path = self.get_thumbnail_path(file.blob_id)
        self.atomic_write(path, encryption_client.encrypt(self.store_label(path), thumbnail))
        return thumbnail

    def get_thumbnail_for_file(self, filename: str, user: User) -> Optional[tuple[int, bytes]]:
        """Get or create a user's file's thumbnail, as (blob_id, JPEG bytes)."""
        try:
            file = self.get_file(filename, user)
        except (FileNotFoundError, ValueError) as e:
            log_event(
                "file_store", "file_store.thumbnail_lookup_failed",
                level=logging.ERROR, exc_info=e,
                error_type=type(e).__name__,
            )
            return None
        thumbnail = self._read_thumbnail(file.blob_id) or self.create_thumbnail(file)
        return (file.blob_id, thumbnail) if thumbnail is not None else None

    def plaintext_files(self) -> Iterator[Path]:
        yield from super().plaintext_files()
        limit = ConfigManager().file_store.encrypted_file_max_bytes
        for blob_id, file in sorted(self.get_metadata().files.items()):
            if not file.encrypted and file.size <= limit and self._blob_path(blob_id).exists():
                yield self._blob_path(blob_id)
        if self.thumbnails_dir.exists():
            for path in sorted(self.thumbnails_dir.glob("*.jpg")):
                if not is_sealed(path.read_bytes()):
                    yield path

    def encrypt_plaintext_file(self, path: Path) -> bool:
        if path.parent == self.files_dir:
            return self._encrypt_blob(int(path.name))
        if path.parent == self.thumbnails_dir:
            data = path.read_bytes()
            if is_sealed(data):
                return False
            self.atomic_write(path, encryption_client.encrypt(self.store_label(path), data))
            return True
        return super().encrypt_plaintext_file(path)

    def _encrypt_blob(self, blob_id: int) -> bool:
        """Seal a small plaintext blob and flag it encrypted; False if there is nothing to do."""
        with self.edit_metadata() as metadata:
            file = metadata.files.get(blob_id)
            if file is None or file.encrypted or file.size > ConfigManager().file_store.encrypted_file_max_bytes:
                return False
            path, label = self._blob_path(blob_id), self._blob_label(blob_id)
            data = path.read_bytes()
            if not self._is_sealed_blob(label, data):
                self.atomic_write(path, encryption_client.encrypt(label, data))
            file.encrypted = True
        return True

    @staticmethod
    def _is_sealed_blob(label: str, data: bytes) -> bool:
        """Whether a blob is already sealed: an interrupted run may have sealed it
        without saving the flag, while a plaintext file may happen to start with
        the sealed format's magic bytes."""
        if not is_sealed(data):
            return False
        try:
            encryption_client.decrypt(label, data)
        except EncryptedDataIntegrityError:
            return False
        return True

    def orphan_metadata_path(self) -> Path:
        return self.metadata_file

    def orphan_scan(self) -> OrphanScan:
        blob_ids = self.get_metadata().files
        blobs = frozenset(self.files_dir / str(blob_id) for blob_id in blob_ids)
        thumbnails = frozenset(self.get_thumbnail_path(blob_id) for blob_id in blob_ids)
        return OrphanScan(
            directories=(self.files_dir, self.thumbnails_dir),
            referenced=blobs | thumbnails,
            required=blobs,
        )

    def backup_data(self, backup_dir: Path) -> None:
        """Backup file store data to the backup directory."""
        self._backup_subtree(self.file_store_dir, backup_dir, self.data_sub_dirname)

    def delete_user_data(self, user: User) -> None:
        with self.edit_metadata() as metadata:
            if metadata.users.pop(user.id, None) is not None:
                self._cleanup_unreferenced(metadata)
