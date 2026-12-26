import logging
import os
import re
import subprocess
import tomllib
from pathlib import Path
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from web_app.config import ConfigManager, EncryptionConfig


def test_nginx_forwards_original_https_scheme():
    nginx_config = Path("nabicat.conf").read_text()

    assert nginx_config.count("\tproxy_set_header X-Forwarded-Proto $scheme;\n") == 1
    # A location that sets any header would drop the inherited ones.
    assert "\t\tproxy_set_header" not in nginx_config


def test_nginx_serves_only_modern_tls():
    assert "\tssl_protocols TLSv1.2 TLSv1.3;\n" in Path("nabicat.conf").read_text()


def test_nginx_gives_files_their_own_rate_limit_budget():
    nginx_config = Path("nabicat.conf").read_text()
    assets = nginx_config.split("location ~* \\.(?:css|js|", 1)[1].split("}", 1)[0]
    pages = nginx_config.split("\tlocation / {", 1)[1].split("}", 1)[0]

    assert "|webp|" in assets and "|mp4|" in assets
    assert "limit_req zone=assets burst=60 nodelay;" in assets
    assert "limit_req zone=ratelimit burst=20 nodelay;" in pages


def test_nginx_never_spools_encrypted_apps_plaintext_to_disk():
    locations = {
        block.split(" {", 1)[0]: block.split("}", 1)[0]
        for block in Path("nabicat.conf").read_text().split("\tlocation ")[1:]
    }
    files = locations[next(name for name in locations if name.startswith("~* ^/(?:todoist|file_store)/"))]
    pages = locations["~ ^/(?:todoist|metrics|file_store|actions|api)(?:/(?!static/)|$)"]
    uploads = locations["~ ^/(?:file_store/upload|api/push)$"]

    # The whole body fits the buffer, whose size must match the limit.
    assert "\tclient_max_body_size 11m;" in Path("nabicat.conf").read_text()
    assert "client_body_buffer_size 11m;" in pages and "client_max_body_size" not in pages
    assert all("proxy_max_temp_file_size 0;" in location for location in (files, pages))
    assert "proxy_request_buffering off;" in uploads and "proxy_http_version 1.1;" in uploads
    assert "limit_req zone=assets burst=60 nodelay;" in files
    assert "limit_req zone=ratelimit burst=20 nodelay;" in pages


def test_synchronous_app_requests_have_aligned_proxy_and_worker_timeouts():
    nginx_config = Path("nabicat.conf").read_text()
    config = ConfigManager()

    assert config.gunicorn_request_timeout_s == 300
    assert config.gunicorn_graceful_timeout_s == 300
    for directive in (
        "proxy_connect_timeout 300;",
        "proxy_send_timeout 300;",
        "proxy_read_timeout 300;",
    ):
        assert nginx_config.count(directive) == 1


def test_apps_are_local_without_package_dependencies():
    project = tomllib.loads(Path("pyproject.toml").read_text())
    assert not any(requirement.startswith("nabicat-") for requirement in project["project"]["dependencies"])


def test_deployment_uses_isolated_locked_runtime():
    script = Path("update_server.sh").read_text()
    assert 'uv sync --locked --no-dev --group external --managed-python' in script
    assert 'miniforge' not in script
    assert 'pip install' not in script
    assert 'PYTHON_BIN="${PROJECT_DIR}/.venv/bin/python"' in script
    assert 'GUNICORN_BIN="${PROJECT_DIR}/.venv/bin/gunicorn"' in script


def test_ci_excludes_ffmpeg_tests_without_installing_ffmpeg():
    workflow = Path(".github/workflows/cicd.yml").read_text()

    assert 'pytest -q -m "not ffmpeg"' in workflow
    assert "apt-get install --yes redis-server\n" in workflow


def test_health_reports_commit_loaded_by_worker(client, app):
    import web_app.__main__  # noqa: F401

    app.config["DEPLOY_COMMIT"] = "candidate-sha"
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.get_json()["commit"] == "candidate-sha"
    assert isinstance(response.get_json()["pid"], int)


def test_local_apps_share_build_version_and_static_cache(client):
    import web_app.__main__
    from web_app.app import _add_static_version, STATIC_VERSION

    worker_source = client.get("/service-worker.js").text
    assert "__NABICAT_" not in worker_source
    assert '"/tubio/audio/"' in worker_source
    for app_id in ("loft",):
        assert app_id in web_app.__main__.app.blueprints
        assert f'"/{app_id}/static/"' in worker_source
        values = {}
        _add_static_version(f"{app_id}.static", values)
        assert values == {"v": STATIC_VERSION}


def test_web_launcher_keeps_minimal_option_surface():
    import web_app.__main__ as web_main

    result = CliRunner().invoke(web_main.cli_start, ["--help"])

    assert result.exit_code == 0
    for option in ("--debug", "--port", "--help"):
        assert option in result.output
    for removed_option in (
        "--host",
        "--qa",
        "--qa-data-root",
        "--reload",
        "--auto-admin-login",
    ):
        assert removed_option not in result.output


def test_debug_launcher_retains_existing_runtime_behavior():
    import web_app.__main__ as web_main

    config = ConfigManager()
    previous_debug = config.debug_mode
    previous_cookie_name = web_main.app.config["SESSION_COOKIE_NAME"]
    with (
        patch.object(web_main, "configure_logging"),
        patch.object(web_main, "ensure_local_redis"),
        patch.object(web_main.app, "run") as app_run,
    ):
        result = CliRunner().invoke(
            web_main.cli_start,
            ["--debug", "--port", "12345"],
        )
    try:
        assert result.exit_code == 0, result.output
        assert config.debug_mode is True
        assert config.flask_session_cookie_name == config.debug_session_cookie_name
        assert web_main.app.config["SESSION_COOKIE_NAME"] == "session_debug"
        app_run.assert_called_once_with(
            host=config.server_host,
            port=12345,
            debug=True,
        )
    finally:
        config.debug_mode = previous_debug
        web_main.app.config["SESSION_COOKIE_NAME"] = previous_cookie_name


def test_debug_reloader_parent_does_not_log_server_started():
    import web_app.__main__ as web_main

    config = ConfigManager()
    previous_debug = config.debug_mode
    previous_cookie_name = web_main.app.config["SESSION_COOKIE_NAME"]
    with (
        patch.dict("os.environ", {}, clear=True),
        patch.object(web_main, "configure_logging"),
        patch.object(web_main, "ensure_local_redis"),
        patch.object(web_main, "log_event") as log_event,
        patch.object(web_main.app, "run"),
    ):
        result = CliRunner().invoke(web_main.cli_start, ["--debug"])
    try:
        assert result.exit_code == 0, result.output
        log_event.assert_not_called()
    finally:
        config.debug_mode = previous_debug
        web_main.app.config["SESSION_COOKIE_NAME"] = previous_cookie_name


def test_non_debug_launcher_uses_normal_session_cookie():
    import web_app.__main__ as web_main

    config = ConfigManager()
    previous_debug = config.debug_mode
    previous_cookie_name = web_main.app.config["SESSION_COOKIE_NAME"]
    with (
        patch.dict("os.environ", {"FLASK_SECRET_KEY": "normal-secret"}),
        patch.object(web_main, "configure_logging"),
        patch.object(web_main, "ensure_local_redis"),
        patch.object(web_main.app, "run"),
    ):
        result = CliRunner().invoke(web_main.cli_start, ["--port", "12346"])
    try:
        assert result.exit_code == 0, result.output
        assert config.debug_mode is False
        assert config.flask_session_cookie_name == config.session_cookie_name
        assert web_main.app.config["SESSION_COOKIE_NAME"] == "session"
        assert config.debug_session_cookie_name != config.session_cookie_name
    finally:
        config.debug_mode = previous_debug
        web_main.app.config["SESSION_COOKIE_NAME"] = previous_cookie_name


def test_build_version_uses_nearest_ancestor_tag(monkeypatch, tmp_path):
    from web_app import app as app_module

    def git(*args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args],
            cwd=tmp_path, stderr=subprocess.DEVNULL,
        ).decode().strip()

    git("init", "-b", "main")
    git("commit", "--allow-empty", "-m", "Initial")
    monkeypatch.setattr(app_module, "__file__", str(tmp_path / "web_app" / "app.py"))
    initial = git("rev-parse", "HEAD")
    assert app_module._load_build_version() == (initial, False)
    git("tag", "v1")
    git("commit", "--allow-empty", "-m", "Next release")
    git("tag", "v2")
    assert app_module._load_build_version() == ("v2", True)
    git("commit", "--allow-empty", "-m", "After release")
    deployed = git("rev-parse", "HEAD")
    assert app_module._load_build_version() == ("v2", True)
    assert app_module._load_static_version() == deployed
    assert deployed != initial
    git("checkout", "-b", "other", initial)
    git("commit", "--allow-empty", "-m", "Unrelated release")
    git("tag", "v99")
    git("checkout", "main")
    assert app_module._load_build_version() == ("v2", True)


def test_launcher_uses_build_version_loaded_at_server_start(client, monkeypatch):
    monkeypatch.setitem(client.application.config, "BUILD_VERSION", "release-2026.07.29")
    monkeypatch.setitem(client.application.config, "BUILD_VERSION_IS_TAG", True)
    with patch("web_app.app._load_build_version") as load_build_version:
        response = client.get("/apps")

    assert response.status_code == 200
    assert response.data.count(b"release-2026.07.29") == 2
    assert b"abc123def456" not in response.data
    load_build_version.assert_not_called()


def test_launcher_build_version_falls_back_to_abbreviated_commit(client, monkeypatch):
    monkeypatch.setitem(client.application.config, "BUILD_VERSION", "abc123def456789")
    monkeypatch.setitem(client.application.config, "BUILD_VERSION_IS_TAG", False)

    response = client.get("/apps")

    assert response.status_code == 200
    assert b"abc123def456" in response.data
    assert b"abc123d" in response.data


@pytest.mark.parametrize("patch_text,unit", [
    (None, "nabicat-deploy@delivery-id.service"),
    ("patch contents", "nabicat-deploy-patch@delivery-id.service"),
])
def test_update_server_starts_fixed_deployment_unit_without_sudo(tmp_path, monkeypatch, patch_text, unit):
    from web_app.api import update_server

    monkeypatch.setattr(ConfigManager(), "deployment_spool_dir", tmp_path)
    monkeypatch.setattr(ConfigManager(), "deployment_patches_enabled", True)
    monkeypatch.setattr("web_app.api.uuid.uuid4", lambda: "delivery-id")
    old_umask = os.umask(0o077)
    try:
        with patch("web_app.api.subprocess.run") as run:
            update_server(patch_text)
    finally:
        os.umask(old_umask)

    assert run.call_args.args[0] == ["systemctl", "start", "--no-block", unit]
    patch_file = tmp_path / "delivery-id.patch"
    if patch_text is None:
        assert not patch_file.exists()
    else:
        assert patch_file.read_text() == patch_text
        assert patch_file.stat().st_mode & 0o777 == ConfigManager().deployment_patch_file_mode


def test_update_server_discards_patch_when_unit_cannot_start(tmp_path, monkeypatch):
    from web_app.api import update_server

    monkeypatch.setattr(ConfigManager(), "deployment_spool_dir", tmp_path)
    monkeypatch.setattr(ConfigManager(), "deployment_patches_enabled", True)
    with patch("web_app.api.subprocess.run", side_effect=subprocess.CalledProcessError(1, "systemctl")):
        with pytest.raises(subprocess.CalledProcessError):
            update_server("patch contents")
    assert not list(tmp_path.iterdir())


def test_deployment_units_run_update_script_as_deploy_user():
    script = Path("update_server.sh").read_text()
    deploy = re.search(r'cat >"\$DEPLOY_UNIT_FILE" <<EOF\n(.*?)\nEOF', script, re.DOTALL).group(1)
    patch_unit = re.search(r'cat >"\$DEPLOY_PATCH_UNIT_FILE" <<EOF\n(.*?)\nEOF', script, re.DOTALL).group(1)

    for unit in (deploy, patch_unit):
        assert "User=${USER_NAME}" in unit
        assert "Type=oneshot" in unit
    assert "ExecStart=/bin/bash update_server.sh\n" in deploy + "\n"
    assert "StandardInput=file:${SPOOL_DIR}/%i.patch" in patch_unit
    assert "ExecStart=/bin/bash update_server.sh -p" in patch_unit
    assert "ExecStopPost=/bin/rm -f ${SPOOL_DIR}/%i.patch" in patch_unit


def test_scheduled_job_systemd_configuration():
    config = ConfigManager()

    assert config.scheduled_job_service_unit_name == (
        "nabicat-scheduled-job@.service"
    )
    assert config.scheduled_job_timeout_s == 3600
    assert config.scheduled_job_timers == (
        ("nabicat-backup.timer", "backup", "Sun *-*-* 00:00:00"),
        (
            "nabicat-cookie-keepalive.timer",
            "cookie-keepalive",
            "*-*-* 04:00:00",
        ),
        (
            "nabicat-download-health-check.timer",
            "download-health-check",
            "*-*-* 04:10:00",
        ),
    )


def test_deployment_installs_templated_scheduled_job_service():
    script = Path("update_server.sh").read_text()
    service = re.search(
        r'cat >"\$SCHEDULED_JOB_SERVICE_FILE" <<EOF\n(.*?)\nEOF',
        script,
        re.DOTALL,
    )

    assert service is not None
    assert "Type=oneshot" in service.group(1)
    assert "Requires=redis-server.service" in service.group(1)
    assert "After=network-online.target redis-server.service" in service.group(1)
    assert "TimeoutStartSec=${SCHEDULED_JOB_TIMEOUT}" in service.group(1)
    assert "User=${APP_USER}" in service.group(1)
    assert "WorkingDirectory=${PROJECT_DIR}" in service.group(1)
    assert (
        'ExecStart=${FLOCK_BIN} "${LOCK_PATH}" "${PYTHON_BIN}" '
        "-m web_app.scheduled_jobs %i"
    ) in service.group(1)
    assert 'PYTHON_BIN="${PROJECT_DIR}/.venv/bin/python"' in script
    assert "FLOCK_BIN=$(which flock)" in script
    assert 'exec 9<"$LOCK_PATH"\nflock 9' in script
    assert (
        'sudo cp "$SCHEDULED_JOB_SERVICE_FILE" '
        '"/etc/systemd/system/${SCHEDULED_JOB_SERVICE_UNIT}"'
    ) in script


def test_deployment_loads_scheduled_config_from_candidate_before_reconciling():
    script = Path("update_server.sh").read_text()
    reset_index = script.index('git reset --hard "$CANDIDATE_COMMIT"')
    scheduled_config_index = script.index(
        "print(config.scheduled_job_service_unit_name)", reset_index
    )
    scheduled_backup_index = script.index(
        'backup_system_file "/etc/systemd/system/${SCHEDULED_JOB_SERVICE_UNIT}"', reset_index
    )
    dependency_install_index = script.index(
        "install_runtime_requirements",
        scheduled_backup_index,
    )

    assert reset_index < scheduled_config_index
    assert scheduled_config_index < scheduled_backup_index < dependency_install_index
    assert "deployment_is_reconciled" not in script
    assert 'if [[ "${#DEPLOY_CONFIG[@]}" -lt 12 ]]; then' in script
    assert 'print(config.gunicorn_worker_class)' in script
    assert 'print(config.gunicorn_threads)' in script
    assert '--worker-class ${GUNICORN_WORKER_CLASS} --threads ${GUNICORN_THREADS}' in script


def test_deployment_installs_persistent_scheduled_job_timers():
    script = Path("update_server.sh").read_text()
    timer = re.search(
        r'cat >"\$TIMER_FILE" <<EOF\n(.*?)\nEOF',
        script,
        re.DOTALL,
    )

    assert timer is not None
    assert "OnCalendar=${ON_CALENDAR}" in timer.group(1)
    assert "Persistent=true" in timer.group(1)
    assert (
        "Unit=${SCHEDULED_JOB_SERVICE_UNIT%@.service}@${JOB_NAME}.service"
        in timer.group(1)
    )
    assert "WantedBy=timers.target" in timer.group(1)
    assert (
        'sudo cp "${BACKUP_DIR}/${timer_name}.new" '
        '"/etc/systemd/system/${timer_name}"'
    ) in script
    assert script.index('if ! wait_for_commit "http://127.0.0.1:5000') < script.index(
        'sudo systemctl enable --now "${SCHEDULED_JOB_TIMER_NAMES[@]}"'
    )


def test_scheduled_job_units_are_rollback_safe_on_first_migration():
    script = Path("update_server.sh").read_text()
    restore_file = re.search(
        r"restore_system_file\(\) \{\n(.*?)\n\}",
        script,
        re.DOTALL,
    )
    restore = re.search(
        r"restore_scheduled_job_units\(\) \{\n(.*?)\n\}",
        script,
        re.DOTALL,
    )
    enable_restored = re.search(
        r"enable_restored_scheduled_job_timers\(\) \{\n(.*?)\n\}",
        script,
        re.DOTALL,
    )
    rollback = re.search(r"rollback\(\) \{\n(.*?)\n\}", script, re.DOTALL)

    assert restore_file is not None
    assert restore is not None
    assert enable_restored is not None
    assert rollback is not None
    assert (
        'backup_system_file "/etc/systemd/system/${SCHEDULED_JOB_SERVICE_UNIT}" '
        '"$SCHEDULED_JOB_SERVICE_UNIT"'
    ) in script
    assert (
        'backup_system_file "/etc/systemd/system/${timer_name}" "$timer_name"'
        in script
    )
    assert (
        'if [[ -f "${BACKUP_DIR}/${timer_name}.missing" ]]; then'
        in restore.group(1)
    )
    assert (
        'sudo systemctl disable --now "$timer_name" || true'
        in restore.group(1)
    )
    assert 'sudo systemctl stop "$timer_name" || true' in restore.group(1)
    assert (
        'sudo systemctl stop '
        '"${SCHEDULED_JOB_SERVICE_UNIT%@.service}@${job_name}.service" || true'
        in restore.group(1)
    )
    assert 'if [[ -f "${BACKUP_DIR}/${name}.missing" ]]; then' in (
        restore_file.group(1)
    )
    assert 'sudo rm -f -- "$target"' in restore_file.group(1)
    assert (
        'restore_system_file "/etc/systemd/system/${timer_name}" "$timer_name"'
        in restore.group(1)
    )
    assert (
        'restore_system_file "/etc/systemd/system/${SCHEDULED_JOB_SERVICE_UNIT}" '
        '"$SCHEDULED_JOB_SERVICE_UNIT"'
    ) in restore.group(1)
    assert (
        'if [[ ! -f "${BACKUP_DIR}/${timer_name}.missing" ]]; then'
        in enable_restored.group(1)
    )
    assert (
        'sudo systemctl enable --now "$timer_name"'
        in enable_restored.group(1)
    )
    assert rollback.group(1).index('if wait_for_commit') < rollback.group(1).index(
        'enable_restored_scheduled_job_timers'
    )



@patch("web_app.api.parse_request", return_value={"patch": "patch contents"})
def test_api_update_refuses_patches_while_disabled(_parse_request, client, tmp_path, monkeypatch, caplog):
    import web_app.__main__  # noqa: F401

    monkeypatch.setattr(ConfigManager(), "deployment_spool_dir", tmp_path)
    with patch("web_app.api.subprocess.run") as run, caplog.at_level(logging.WARNING):
        response = client.post("/api/update", json={})

    assert response.status_code == 400
    assert response.get_json()["error"] == ConfigManager().deployment_patches_disabled_message
    assert "patch_deployments_disabled" in caplog.text
    run.assert_not_called()
    assert not list(tmp_path.iterdir())


@patch("web_app.api.parse_request", return_value={"patch": "patch contents"})
def test_api_update_queues_patch_when_enabled(_parse_request, client, tmp_path, monkeypatch):
    import web_app.__main__  # noqa: F401

    monkeypatch.setattr(ConfigManager(), "deployment_spool_dir", tmp_path)
    monkeypatch.setattr(ConfigManager(), "deployment_patches_enabled", True)
    with patch("web_app.api.subprocess.run") as run:
        response = client.post("/api/update", json={})

    assert response.status_code == 200
    assert response.get_json()["patch_size"] == "0.01 kB"
    assert run.call_args.args[0][-1].startswith("nabicat-deploy-patch@")


def test_production_logging_identifies_worker_and_thread():
    from web_app import logging_utils

    with (
        patch.object(logging_utils, "ConcurrentRotatingFileHandler") as handler,
        patch.object(logging_utils.logging, "basicConfig") as basic_config,
    ):
        logging_utils.configure_logging(debug=False)

    config = ConfigManager()
    handler.assert_called_once_with(
        str(config.log_file_path.resolve()),
        chmod=config.app_data_file_mode,
        maxBytes=config.dev.log_rotation_max_bytes,
        backupCount=config.dev.log_rotation_backup_count,
    )
    log_format = basic_config.call_args.kwargs["format"]
    assert "worker=%(process)d" in log_format
    assert "thread=%(thread)d" in log_format
    assert logging.getLogger("redis").level == logging.INFO


def test_prod_data_sync_excludes_server_backups_and_logs(tmp_path):
    from scripts.api_helper import sync_data_from_prod

    with patch("scripts.api_helper.subprocess.run") as run:
        run.return_value.returncode = 0
        result = CliRunner().invoke(
            sync_data_from_prod,
            ["--dest", str(tmp_path)],
        )

    assert result.exit_code == 0
    command = run.call_args.args[0]
    assert "--exclude=backups/" in command
    assert "--exclude=data/logs/" in command
    assert "--rsync-path=sudo -u nabi rsync" in command
    assert command[-2] == "nabicat.site:/home/nabi/.nabicat"


def test_prod_entry_logs_gunicorn_worker_start(caplog, monkeypatch):
    import web_app.__main__ as web_main

    monkeypatch.setenv("FLASK_SECRET_KEY", "test-secret-key")

    with (
        patch.object(web_main, "configure_logging"),
        patch.object(web_main, "ensure_local_redis"),
        patch.object(web_main, "Repo") as repo,
        caplog.at_level(logging.INFO),
    ):
        repo.return_value.head.commit.hexsha = "candidate-sha"
        web_main.prod_entry()

    assert '"event": "worker.started"' in caplog.text
    assert '"event": "server.started"' not in caplog.text


def _keyholder_unit(script: str) -> str:
    unit = re.search(r'cat >"\$KEYHOLDER_UNIT_FILE" <<EOF\n(.*?)\nEOF', script, re.DOTALL)
    assert unit is not None
    return unit.group(1)


def test_deployment_installs_keyholder_unit_matching_config():
    script = Path("update_server.sh").read_text()
    unit = _keyholder_unit(script)
    socket_path = EncryptionConfig.production_socket_path  # the default, not the test override

    assert "ExecStart=${PYTHON_BIN} -m web_app.encryption.keyholder" in unit
    assert "User=${APP_USER}" in unit
    assert f"RuntimeDirectory={socket_path.parent.name}" in unit
    assert socket_path.parent == Path("/run") / socket_path.parent.name
    assert "RuntimeDirectoryMode=0700" in unit
    assert "LimitCORE=0" in unit
    assert 'backup_system_file "/etc/systemd/system/${KEYHOLDER_UNIT}" "$KEYHOLDER_UNIT"' in script
    rollback = re.search(r"rollback\(\) \{\n(.*?)\n\}", script, re.DOTALL).group(1)
    assert rollback.index("restore_keyholder_unit") < rollback.index("daemon-reload")
    assert rollback.index("daemon-reload") < rollback.index("restart_restored_keyholder")
    assert "KEYHOLDER" not in _shell_function(script, "stop_application")


def _shell_function(script: str, name: str) -> str:
    match = re.search(rf"{name}\(\) \{{\n(.*?)\n\}}", script, re.DOTALL)
    assert match is not None
    return f"{name}() {{\n{match.group(1)}\n}}"


@pytest.mark.parametrize(("change", "expected"), [
    ("none", "keep"),
    ("unrelated", "keep"),
    ("keyholder_source", "restart"),
    ("unit", "restart"),
    ("first_install", "restart"),
])
def test_keyholder_restarts_only_when_it_changes(tmp_path, change, expected):
    script = Path("update_server.sh").read_text()
    repo = tmp_path / "repo"
    (repo / "web_app" / "encryption").mkdir(parents=True)
    source = repo / "web_app" / "encryption" / "keyholder.py"
    source.write_text("v1\n")
    (repo / "other.py").write_text("v1\n")

    def git(*args):
        return subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
            cwd=repo, check=True, capture_output=True, text=True,
        ).stdout.strip()

    git("init", "-q")
    git("add", ".")
    git("commit", "-qm", "previous")
    previous = git("rev-parse", "HEAD")
    if change == "keyholder_source":
        source.write_text("v2\n")
    if change == "unrelated":
        (repo / "other.py").write_text("v2\n")
    git("commit", "-qam", "candidate", "--allow-empty")
    candidate = git("rev-parse", "HEAD")

    installed_dir = tmp_path / "etc"
    installed_dir.mkdir()
    new_unit = tmp_path / "new.service"
    new_unit.write_text("[Service]\n")
    if change != "first_install":
        (installed_dir / "nabicat-keyholder.service").write_text(
            "[Service]\nChanged=1\n" if change == "unit" else "[Service]\n"
        )

    sources = re.search(r"KEYHOLDER_SOURCES=\(\n.*?\n\)", script, re.DOTALL).group(0)
    function = _shell_function(script, "keyholder_needs_restart").replace(
        "/etc/systemd/system/", f"{installed_dir}/"
    )
    program = "\n".join([
        'sudo() { "$@"; }',
        'KEYHOLDER_UNIT="nabicat-keyholder.service"',
        sources,
        f"PREVIOUS_COMMIT={previous}",
        f"CANDIDATE_COMMIT={candidate}",
        function,
        f'if keyholder_needs_restart "{new_unit}"; then echo restart; else echo keep; fi',
    ])
    result = subprocess.run(["bash", "-c", program], cwd=repo, capture_output=True, text=True)

    assert result.stdout.strip() == expected, result.stderr
