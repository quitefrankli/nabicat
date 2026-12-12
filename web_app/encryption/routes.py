"""Unlock and lock pages, and the app-wide handling of locked or tampered data."""

from __future__ import annotations

import logging

import flask
from flask import Blueprint, render_template, request
from werkzeug.exceptions import InternalServerError

from web_app.auth import limiter
from web_app.blueprint_registration import register_app_name, require_admin_blueprint
from web_app.config import ConfigManager
from web_app.encryption import client
from web_app.encryption.errors import (
    EncryptedDataIntegrityError,
    EncryptedDataLocked,
    KeyringMissing,
    WrongPassphrase,
)
from web_app.error_pages import http_error_response, is_page_navigation
from web_app.logging_utils import log_event

encryption_api = Blueprint(
    "encryption_api", __name__, template_folder="templates", url_prefix="/encryption",
)
require_admin_blueprint(encryption_api)
register_app_name(encryption_api, "Encryption")


def require_unlocked_blueprint(blueprint: Blueprint, app: str) -> None:
    """Serve a blueprint whose routes use encrypted data only while unlocked.

    Checking up front keeps a locked store from surfacing as a 500 through a
    route's broad error handling. Pages get the locked page; other requests
    get a JSON 503 whose ``error`` the page can show.
    """
    @blueprint.before_request
    def _require_unlocked():
        if request.endpoint != f"{blueprint.name}.static":
            client.require_unlocked()

    @blueprint.errorhandler(EncryptedDataLocked)
    def _encrypted_data_locked(error: EncryptedDataLocked):
        if is_page_navigation():
            return encrypted_data_locked(error)
        log_event(
            app, f"{app}.locked_request_rejected", level=logging.WARNING,
            route=request.url_rule.rule if request.url_rule else None,
            method=request.method, status=503,
        )
        return {"error": _LOCKED_MESSAGE}, 503


@encryption_api.app_errorhandler(EncryptedDataLocked)
def encrypted_data_locked(_error: EncryptedDataLocked):
    log_event(
        "encryption", "encryption.locked_request_rejected", level=logging.WARNING,
        route=request.url_rule.rule if request.url_rule else None,
        method=request.method, status=503,
    )
    if is_page_navigation():
        return render_template("encryption_locked.html"), 503
    return _LOCKED_MESSAGE, 503


@encryption_api.app_errorhandler(EncryptedDataIntegrityError)
def encrypted_data_integrity_failed(error: EncryptedDataIntegrityError):
    log_event(
        "encryption", "encryption.integrity_failed", level=logging.ERROR,
        store_path=error.aad, error_type=type(error).__name__, exc_info=error,
    )
    return http_error_response(InternalServerError())


@encryption_api.route("/unlock", methods=["GET"])
def unlock_page():
    try:
        status = client.status()
        state = "unlocked" if status.unlocked else "locked" if status.keyring else "no_keyring"
    except EncryptedDataLocked:
        state = "unavailable"
    return render_template("encryption_unlock.html", state=state)


@encryption_api.route("/unlock", methods=["POST"])
@limiter.limit(lambda: ConfigManager().encryption.unlock_rate_limit)
def unlock():
    try:
        client.unlock(request.form.get("passphrase", ""))
    except (WrongPassphrase, KeyringMissing, EncryptedDataLocked) as error:
        reason = {
            WrongPassphrase: "wrong_passphrase",
            KeyringMissing: "no_keyring",
            EncryptedDataLocked: "keyholder_unavailable",
        }[type(error)]
        log_event(
            "encryption", "encryption.unlock_rejected", level=logging.WARNING,
            reason=reason, source="web",
        )
        flask.flash(_UNLOCK_REJECTED_MESSAGES[reason], category="error")
        return flask.redirect(flask.url_for(".unlock_page"))
    log_event("encryption", "encryption.unlocked", source="web")
    flask.flash("Encrypted data is unlocked.", category="success")
    return flask.redirect(flask.url_for(".unlock_page"))


@encryption_api.route("/lock", methods=["POST"])
def lock():
    try:
        client.lock()
    except EncryptedDataLocked:
        # An unreachable key-holder holds no key, so the data is already locked.
        log_event(
            "encryption", "encryption.lock_rejected", level=logging.WARNING,
            reason="keyholder_unavailable", source="web",
        )
    else:
        log_event("encryption", "encryption.locked", source="web")
    flask.flash("Encrypted data is locked.", category="success")
    return flask.redirect(flask.url_for(".unlock_page"))


_LOCKED_MESSAGE = "Encrypted data is locked until an admin unlocks the server."

_UNLOCK_REJECTED_MESSAGES = {
    "wrong_passphrase": "That passphrase is not correct.",
    "no_keyring": "No keyring exists yet. Run `keyring init` on the server first.",
    "keyholder_unavailable": "The key-holder is not running.",
}
