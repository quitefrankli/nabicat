import base64
import gzip
import zlib
import mimetypes
import subprocess
import logging
import os
import uuid
import time
from datetime import datetime
from functools import wraps

from flask import request, jsonify, Blueprint, current_app
from werkzeug.datastructures import FileStorage

from web_app.data_interface import DataInterface
from web_app.auth import parse_request, authenticate_user, generate_ephemeral_keypair, limiter
from web_app.data_registry import get_all_data_interfaces
from web_app.llm import LLMError, LLMRequest, active_provider_name, complete
from web_app.file_store.data_interface import DataInterface as FileStoreDataInterface
from web_app.config import ConfigManager
from web_app.errors import APIError, AuthenticationError
from web_app.api_auth import issue_api_token, authenticate_api_token
from web_app.api.logs import read_logs
from web_app.logging_utils import log_event
from web_app.maintenance import get_maintenance_jobs
from web_app.file_transfer import file_download_response, parse_upload_request


from web_app.extensions import csrf

GITHUB_EVENT_HEADER = "X-GitHub-Event"
api_api = Blueprint("api_api", __name__, url_prefix="/api")
csrf.exempt(api_api)


def _handle_api_error(func):
    """Decorator to handle APIError exceptions consistently."""
    @wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except APIError as e:
            status = e.status if isinstance(e, AuthenticationError) else 400
            log_event(
                "api", "api.request_rejected",
                level=logging.WARNING, reason=e.reason, status=status,
                operation=request.endpoint, error_type=type(e).__name__, exc_info=True,
            )
            return jsonify({"error": str(e)}), status
    return wrapper


def _get_required_field(request_body: dict, field: str) -> str:
    """Get a required field from request body or raise APIError."""
    try:
        return request_body[field]
    except KeyError:
        log_event(
            "api", "api.request_rejected",
            level=logging.WARNING, reason="missing_required_field", field=field,
        )
        raise APIError(f"Missing required field: {field}")


def _get_file_name(request_body: dict) -> str:
    name = _get_required_field(request_body, "name")
    if not isinstance(name, str) or not name:
        raise APIError("File name must be a non-empty string")
    return name


@api_api.route('/logs', methods=['POST'])
@_handle_api_error
def api_logs():
    authenticate_api_token(request.headers.get('Authorization', ''), require_admin=True)
    options = request.get_json(silent=True)
    if not isinstance(options, dict):
        raise APIError('Expected a JSON object')
    return jsonify(read_logs(options))


def update_server(patch: str | None = None):
    """Queue a deployment without any privilege beyond starting it.

    A polkit rule lets the app user start only the deployment unit templates,
    which run update_server.sh as the deploy user. A patch is handed over
    through the shared spool directory, readable by the deploy user's group.
    """
    config = ConfigManager()
    if patch is not None and not config.deployment_patches_enabled:
        raise APIError(config.deployment_patches_disabled_message, reason="patch_deployments_disabled")
    deployment_id = str(uuid.uuid4())
    template = config.deployment_unit_name
    patch_path = None
    if patch is not None:
        patch_path = config.deployment_spool_dir / f"{deployment_id}.patch"
        fd = os.open(patch_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, config.deployment_patch_file_mode)
        # The service UMask would otherwise hide the patch from the deploy user.
        os.fchmod(fd, config.deployment_patch_file_mode)
        with os.fdopen(fd, "w", encoding="utf-8") as patch_file:
            patch_file.write(patch)
        template = config.deployment_patch_unit_name
    unit = template.replace("@.service", f"@{deployment_id}.service")
    log_event("api", "api.update_started", has_patch=patch is not None, deployment_id=deployment_id)
    try:
        subprocess.run(
            ["systemctl", "start", "--no-block", unit],
            check=True, capture_output=True, timeout=config.deployment_start_timeout_s,
        )
    except (OSError, subprocess.SubprocessError):
        if patch_path is not None:
            patch_path.unlink(missing_ok=True)
        raise


@api_api.route("/health", methods=["GET"])
def health():
    return jsonify({
        "status": "ok",
        "commit": current_app.config.get("DEPLOY_COMMIT", "unknown"),
        "pid": os.getpid(),
    })


@api_api.route("/token", methods=["POST"])
@limiter.limit(lambda: ConfigManager().rate_limits.api_token)
@_handle_api_error
def api_token():
    body = parse_request(require_login=False, require_admin=False)
    username, password = body.get("username"), body.get("password")
    if (
        not isinstance(username, str) or not isinstance(password, str)
        or not username or not password
        or not authenticate_user(username, password, require_admin=False)
    ):
        log_event("api", "api.token_login_rejected", level=logging.WARNING,
                  reason="invalid_credentials", status=401)
        raise AuthenticationError("Invalid credentials", status=401)
    token = issue_api_token(username)
    log_event("api", "api.token_issued", user=username,
              lifetime_s=ConfigManager().api_jwt_lifetime_s, status=200)
    response = jsonify(access_token=token, token_type="Bearer",
                       expires_in=ConfigManager().api_jwt_lifetime_s)
    response.headers["Cache-Control"] = "no-store"
    return response


def handle_github_webhook():
    # for the webhook, login creds are supplied in the authorization header
    request_body = parse_request(require_login=False, require_admin=False)

    if request.headers.get(GITHUB_EVENT_HEADER) != "push":
        log_event(
            "api", "api.webhook_ignored",
            webhook_event=request.headers.get(GITHUB_EVENT_HEADER),
        )
        return jsonify({"status": "ignored"}), 200
        
    ref = request_body.get("ref")
    if ref != "refs/heads/main":
        log_event("api", "api.webhook_ignored", ref=ref, reason="non_main_branch")
        return jsonify({"status": "ignored"}), 200

    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Basic "):
        return jsonify({"error": "Missing or invalid Authorization header"}), 401

    encoded_credentials = auth_header.split(" ")[1]
    decoded_bytes = base64.b64decode(encoded_credentials)
    decoded_credentials = decoded_bytes.decode("utf-8")

    try:
        username, password = decoded_credentials.split(":", 1)
    except ValueError:
        log_event(
            "api", "api.webhook_rejected",
            level=logging.WARNING, reason="invalid_credentials_format",
        )
        return jsonify({"error": "Invalid credentials format"}), 400
    
    if not authenticate_user(username, password):
        log_event(
            "api", "api.webhook_rejected",
            level=logging.WARNING, user=username, reason="invalid_credentials",
        )
        return jsonify({"error": "Invalid credentials"}), 401
    
    log_event("api", "api.webhook_update_accepted", user=username)
    update_server()

    return jsonify({
        "success": True, 
    }), 200

@api_api.route("/update", methods=["POST"])
@_handle_api_error
def api_update():
    if GITHUB_EVENT_HEADER in request.headers:
        return handle_github_webhook()
    
    request_body = parse_request()
    
    # check if the request contains username and password in body
    # or if the username and password are provided in the Authorization header
    patch = request_body.get("patch", None)
    if not patch:
        update_server()
        log_event("api", "api.update_accepted", has_patch=False)
        return jsonify({"success": True}), 200
    
    patch: str
    size_kb = len(patch) / 1e3
    update_server(patch)
    log_event("api", "api.update_accepted", has_patch=True, patch_size_kb=round(size_kb, 2))
    
    return jsonify({
        "success": True, 
        "patch_size": f"{size_kb:.2f} kB",
    }), 200

@api_api.route("/backup", methods=["POST"])
@_handle_api_error
def api_backup():
    request_body = parse_request()

    backup_dir = DataInterface().generate_backup_dir()
    DataInterface().backup_data(backup_dir)
    data_interfaces = get_all_data_interfaces()
    for data_interface_class in data_interfaces:
        data_interface_class().backup_data(backup_dir)

    log_event(
        "api", "api.backup_completed",
        user=request_body.get("username"),
        data_interfaces=len(data_interfaces),
    )

    return jsonify({"success": True, "message": "Backup complete"})

@api_api.route("/maintenance", methods=["POST"])
@_handle_api_error
def api_maintenance():
    """List registered maintenance jobs, or run one (dry run unless dry_run is false)."""
    request_body = parse_request()
    jobs = get_maintenance_jobs()
    name = request_body.get("job")
    if name is None:
        return jsonify({
            "jobs": [{"name": job.name, "description": job.description} for job in jobs.values()],
        })
    job = jobs.get(name)
    if job is None:
        raise APIError(f"Unknown maintenance job: {name}", reason="unknown_maintenance_job")
    dry_run = request_body.get("dry_run", True)
    if not isinstance(dry_run, bool):
        raise APIError("dry_run must be a boolean", reason="invalid_dry_run")

    run_id = uuid.uuid4().hex
    user = request_body.get("username")
    log_event("api", "maintenance.started", user=user, job=name, dry_run=dry_run, run_id=run_id)
    try:
        report = job.run(dry_run)
    except Exception as error:
        log_event(
            "api", "maintenance.failed", level=logging.ERROR, user=user,
            job=name, dry_run=dry_run, run_id=run_id,
            exc_info=error, error_type=type(error).__name__,
        )
        raise
    log_event(
        "api", "maintenance.completed", user=user, job=name, dry_run=dry_run,
        run_id=run_id, items=len(report.details), failed=report.failed,
    )
    return jsonify({
        "success": True, "job": name, "dry_run": dry_run, "run_id": run_id,
        "summary": report.summary, "details": report.details, "failed": report.failed,
    })


@api_api.route("/push", methods=["POST"])
@_handle_api_error
def api_push():
    request_body, upload_stream = parse_upload_request()
    name = _get_file_name(request_body)
    user = DataInterface().load_users()[request_body["username"]]
    try:
        upload = FileStorage(
            stream=upload_stream, filename=name,
            content_type=mimetypes.guess_type(name)[0] or 'application/octet-stream',
        )
        uploaded_bytes = FileStoreDataInterface().save_files([(upload, name)], [], user)
    except (gzip.BadGzipFile, EOFError, zlib.error) as error:
        log_event(
            "api", "api.data_push_rejected", level=logging.WARNING,
            user=user, reason="invalid_encoding", status=400,
            error_type=type(error).__name__, exc_info=True,
        )
        return jsonify({"error": "Invalid compressed file data"}), 400
    except ValueError as error:
        log_event(
            "api", "api.data_push_rejected", level=logging.WARNING,
            user=user, reason="invalid_upload", error_type=type(error).__name__,
            exc_info=True,
        )
        return jsonify({"error": str(error)}), 400
    log_event("api", "api.data_pushed", user=user, bytes=uploaded_bytes)
    return jsonify({"success": True, "message": "Data pushed successfully"}), 200

@api_api.route("/pull", methods=["POST"])
@_handle_api_error
def api_pull():
    request_body = parse_request(require_login=True, require_admin=True)
    name = _get_file_name(request_body)

    username = request_body["username"]
    user = DataInterface().load_users()[username]

    try:
        file = FileStoreDataInterface().get_file(name, user)
    except ValueError as error:
        log_event(
            "api", "api.data_pull_rejected", level=logging.WARNING,
            user=user, reason="invalid_path", error_type=type(error).__name__, exc_info=True,
        )
        return jsonify({"error": str(error)}), 400
    except FileNotFoundError as e:
        log_event(
            "api", "api.data_pull_failed",
            level=logging.WARNING, user=user, reason="not_found",
            error_type=type(e).__name__, exc_info=True,
        )
        return jsonify({"error": str(e)}), 404

    log_event("api", "api.data_pulled", user=user, bytes=file.size)
    return file_download_response(FileStoreDataInterface().open_blob(file), file.size, name)

@api_api.route("/delete", methods=["POST"])
@_handle_api_error
def api_delete():
    request_body = parse_request(require_login=True, require_admin=True)
    name = _get_file_name(request_body)

    username = request_body["username"]
    user = DataInterface().load_users()[username]

    try:
        FileStoreDataInterface().delete_file(name, user)
    except ValueError as error:
        log_event(
            "api", "api.data_delete_rejected", level=logging.WARNING,
            user=user, reason="invalid_path", error_type=type(error).__name__, exc_info=True,
        )
        return jsonify({"error": str(error)}), 400
    except FileNotFoundError as e:
        log_event(
            "api", "api.data_delete_failed",
            level=logging.WARNING, user=user, reason="not_found",
            error_type=type(e).__name__, exc_info=True,
        )
        return jsonify({"error": str(e)}), 404

    log_event("api", "api.data_deleted", user=user)
    return jsonify({"success": True, "message": "Data deleted successfully"}), 200

@api_api.route("/list", methods=["POST"])
@_handle_api_error
def api_list():
    request_body = parse_request(require_login=True, require_admin=True)
    username = request_body["username"]
    user = DataInterface().load_users()[username]
    if 'path' in request_body:
        path = request_body['path']
        if not isinstance(path, str):
            raise APIError('Path must be a relative directory path')
        try:
            directory = FileStoreDataInterface().list_directory(path, user, recent=True)
        except ValueError as error:
            raise APIError(str(error)) from error
        entries = [
            {
                'name': item['name'], 'path': item['path'], 'kind': item['kind'],
                'size': item.get('size'),
                'uploaded_at': datetime.fromtimestamp(item['_modified']).isoformat()
                if item['_modified'] != float('-inf') else '',
            }
            for item in directory.get('items', [])
        ]
        log_event('api', 'api.data_listed', user=user, entries=len(entries))
        return jsonify({'success': True, 'entries': entries}), 200
    details = FileStoreDataInterface().list_files_with_metadata(user)
    files = [file['name'] for file in details]
    file_details = [
        {'name': file['name'], 'uploaded_at': file['modified'].isoformat()}
        for file in details
    ]

    log_event("api", "api.data_listed", user=user, files=len(files))
    return jsonify({"success": True, "files": files, "file_details": file_details}), 200

@api_api.route("/push_cookie", methods=["POST"])
@_handle_api_error
def api_upload_cookie():
    request_body = parse_request(require_login=True, require_admin=True)
    cookie: str = request_body.get("cookie")
    if not cookie:
        return jsonify({"error": "Missing cookie data"}), 400

    DataInterface().atomic_write(
        ConfigManager().tubio.cookie_path, data=cookie.encode('utf-8'),
    )

    log_event(
        "api", "api.cookie_uploaded",
        user=request_body.get("username"), bytes=len(cookie.encode("utf-8")),
    )
    return jsonify({"success": True, "message": "Cookies uploaded successfully"}), 200


@api_api.route("/handshake", methods=["POST"])
@limiter.limit(lambda: ConfigManager().rate_limits.api_handshake)
def api_handshake():
    """
    Initiate ephemeral hybrid encryption handshake.
    
    Returns:
        - session_id: Unique identifier for this encryption session
        - public_key: RSA public key (PEM format) for client to encrypt the AES key
        - expires_in: Seconds until this session expires (default: 300)
    
    Client flow:
        1. Call /handshake to get public_key and session_id
        2. Generate a random 256-bit AES key
        3. Encrypt data: gzip → AES-GCM → base64
        4. Encrypt AES key: RSA-OAEP → base64
        5. Send to API endpoints with req={session_id, encrypted_key, encrypted_data, nonce}
    """
    session_id, public_key = generate_ephemeral_keypair()
    log_event("api", "api.handshake_completed", session_id=session_id)
    
    return jsonify({
        "success": True,
        "session_id": session_id,
        "public_key": public_key,
        "expires_in": ConfigManager().ephemeral_key_ttl_s,
        "algorithm": "RSA-2048-OAEP-SHA256/AES-256-GCM"
    }), 200


@api_api.route("/llm", methods=["POST"])
def api_llm():
    started = time.monotonic()
    username = None
    try:
        body = parse_request(require_login=True, require_admin=True)
        username = body["username"]
        if not isinstance(body.get("input"), str) or not body["input"].strip():
            raise APIError("Invalid field: input")
        for field in ("model", "effort"):
            value = body.get(field)
            if field in body and (not isinstance(value, str) or not value.strip()):
                raise APIError(f"Invalid field: {field}")
    except APIError as error:
        log_event("api", "api.llm.rejected", level=logging.WARNING,
                  user=username, reason=error.reason,
                  error_type=type(error).__name__, exc_info=True)
        return jsonify({"error": "Invalid credentials or request fields"}), (
            error.status if isinstance(error, AuthenticationError) else 400
        )

    config = ConfigManager()
    # "model" names a provider-neutral tier or, failing that, a concrete model.
    model = body.get("model", config.api_llm_default_tier)
    is_tier = model in config.llm.tiers
    try:
        output = complete(LLMRequest(
            prompt=body["input"],
            tier=model if is_tier else config.api_llm_default_tier,
            model=None if is_tier else model,
            effort=body.get("effort"),
            timeout_s=config.api_llm_timeout_s,
            agent="api",
            isolated=True,
        ))
    except LLMError as error:
        status = {"timeout": 504, "unavailable": 503}.get(error.reason, 502)
        # A fresh exception omits provider diagnostics and exception chains.
        safe_error = LLMError("LLM request failed", reason=error.reason)
        log_event("api", "api.llm.failed", level=logging.ERROR, user=username,
                  provider=active_provider_name(), reason=error.reason, status=status,
                  error_type=type(error).__name__, exc_info=safe_error,
                  duration_s=time.monotonic() - started)
        return jsonify({"error": "LLM request failed", "reason": error.reason}), status

    log_event("api", "api.llm.completed", user=username, status=200,
              provider=active_provider_name(),
              input_chars=len(body["input"]), output_chars=len(output),
              duration_s=time.monotonic() - started)
    return jsonify({"success": True, "output": output}), 200
