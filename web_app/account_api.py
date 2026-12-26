import flask
import flask_login
import logging
import re

from flask import request, Blueprint, render_template

from web_app.data_interface import DataInterface
from web_app.auth import TooManyPasswordAttempts, from_req, limiter, verify_password_attempt
from web_app.config import ConfigManager
from web_app.data_registry import get_all_data_interfaces
from web_app.encryption import client as encryption_client
from web_app.encryption.errors import EncryptedDataLocked
from web_app.logging_utils import log_event


account_api = Blueprint('account_api', __name__, url_prefix='/account')

_VISIBLE_ASCII = re.compile(r'[!-~]+')

def _is_local_path(url: str) -> bool:
    """Whether url is a same-site path, so redirecting to it after login is no open redirect.

    Browsers read a backslash as a slash and drop tabs and newlines, which would let a
    path that passes the slash checks become a protocol-relative URL such as //evil.com.
    """
    if any(ch == '\\' or ord(ch) < 0x20 or ord(ch) == 0x7f for ch in url):
        return False
    return url.startswith('/') and not url.startswith('//')

def _return_address() -> str | None:
    """The local page to go to after logging in, if the request names one."""
    next_url = request.args.get('next') or request.form.get('next')
    return next_url if next_url and _is_local_path(next_url) else None

def _credential(key: str) -> str:
    """A login field with any characters that credentials cannot contain left out."""
    return from_req(key).encode('ascii', 'ignore').decode('ascii')

def get_default_redirect():
    return flask.redirect(flask.url_for('.login', next=_return_address()))

@account_api.route('/login', methods=["GET", "POST"])
@limiter.limit(lambda: ConfigManager().rate_limits.login, methods=["POST"])
def login():
    if request.method == "GET":
        return render_template('login.html', next=_return_address())
    
    username = _credential('username')
    password = _credential('password')
    try:
        user = verify_password_attempt(username, password)
    except TooManyPasswordAttempts:
        log_event(
            "account",
            "account.login_failed",
            level=logging.WARNING,
            user=username or None,
            reason="too_many_attempts",
        )
        flask.flash('Too many failed attempts. Please try again later.', category='error')
        return get_default_redirect()

    if user is not None:
        flask_login.login_user(user, remember=True)
        log_event(
            "account",
            "account.login_succeeded",
            user=user,
        )
        return flask.redirect(_return_address() or flask.url_for('apps'))
    else:
        log_event(
            "account",
            "account.login_failed",
            level=logging.WARNING,
            user=username or None,
            reason="invalid_credentials",
        )
        flask.flash('Invalid username or password', category='error')
        return get_default_redirect()

@account_api.route('/logout', methods=['POST'])
@flask_login.login_required
def logout():
    user_id = flask_login.current_user.id
    flask_login.logout_user()
    log_event("account", "account.logged_out", user=user_id)
    flask.flash('You have been logged out', category='info')
    response = flask.redirect(flask.url_for('home', clear_cache=1))
    response.headers["Clear-Site-Data"] = '"cache"'
    response.headers["Cache-Control"] = "private, no-store"
    return response

@account_api.route('/oauth/revoke', methods=["POST"])
@flask_login.login_required
def revoke_oauth():
    from web_app.oauth import revoke_user_tokens
    user_id = flask_login.current_user.id
    revoke_user_tokens(user_id)
    log_event("account", "account.oauth_revoked", user=user_id)
    flask.flash('ChatGPT access has been revoked', category='info')
    return flask.redirect(flask.url_for('accounts'))

def _reject_password_change(user_id: str, reason: str, message: str):
    log_event(
        "account",
        "account.password_change_rejected",
        level=logging.WARNING,
        user=user_id,
        reason=reason,
    )
    flask.flash(message, category='error')
    return render_template('account_password.html'), 400

@account_api.route('/password', methods=["GET", "POST"])
@flask_login.login_required
@limiter.limit(lambda: ConfigManager().rate_limits.account_password, methods=["POST"])
def change_password():
    if request.method == "GET":
        return render_template('account_password.html')

    user_id = flask_login.current_user.id
    new_password = request.form.get('new_password', '')
    if not _VISIBLE_ASCII.fullmatch(new_password):
        return _reject_password_change(
            user_id, "invalid_characters",
            "The new password can't be empty or contain spaces or accented letters",
        )
    try:
        if verify_password_attempt(user_id, request.form.get('current_password', '')) is None:
            return _reject_password_change(user_id, "invalid_password", 'Current password is incorrect')
    except TooManyPasswordAttempts:
        return _reject_password_change(
            user_id, "too_many_attempts", 'Too many failed attempts. Please try again later.'
        )

    with DataInterface().edit_users() as users:
        user = users.get(user_id)
        if user is None:
            return _reject_password_change(user_id, "not_found", 'Account not found')
        user.change_password(new_password)
    # The change ended every session, so start a new one here.
    flask_login.login_user(user, remember=True)
    log_event("account", "account.password_changed", user=user_id)
    flask.flash('Password changed. Your other devices have been signed out.', category='success')
    return flask.redirect(flask.url_for('accounts'))

def _reject_password(user_id: str, reason: str, message: str):
    log_event(
        "account",
        "account.delete_rejected",
        level=logging.WARNING,
        user=user_id,
        reason=reason,
    )
    flask.flash(message, category='error')
    return flask.redirect(flask.url_for('.delete_account'))

@account_api.route('/delete', methods=["GET", "POST"])
@flask_login.login_required
@limiter.limit(lambda: ConfigManager().rate_limits.account_delete, methods=["POST"])
def delete_account():
    if request.method == "GET":
        return render_template('account_delete.html')

    password = request.form.get('password', '')
    current_user_id = flask_login.current_user.id

    try:
        # Deleting encrypted data needs the key; refuse before deleting anything.
        encryption_client.require_unlocked()
    except EncryptedDataLocked:
        log_event(
            "account",
            "account.delete_rejected",
            level=logging.WARNING,
            user=current_user_id,
            reason="encrypted_data_locked",
        )
        flask.flash(
            'Accounts cannot be deleted while the server is locked. Please try again later.',
            category='error',
        )
        return flask.redirect(flask.url_for('.delete_account'))

    try:
        if verify_password_attempt(current_user_id, password) is None:
            return _reject_password(current_user_id, "invalid_password", 'Password is incorrect')
    except TooManyPasswordAttempts:
        return _reject_password(
            current_user_id, "too_many_attempts", 'Too many failed attempts. Please try again later.'
        )

    try:
        with DataInterface().edit_users() as users:
            user = users.get(current_user_id)
            if user is None:
                log_event(
                    "account",
                    "account.delete_rejected",
                    level=logging.WARNING,
                    user=current_user_id,
                    reason="not_found",
                )
                flask_login.logout_user()
                flask.flash('Account not found', category='error')
                return get_default_redirect()

            admin_count = sum(1 for existing_user in users.root if existing_user.is_admin)
            if user.is_admin and admin_count <= 1:
                log_event(
                    "account",
                    "account.delete_rejected",
                    level=logging.WARNING,
                    user=current_user_id,
                    reason="last_admin",
                )
                flask.flash('Cannot delete the last admin account', category='error')
                return flask.redirect(flask.url_for('.delete_account'))

        for data_interface_class in get_all_data_interfaces():
            data_interface_class().delete_user_data(user)
        from web_app.oauth import revoke_user_tokens
        revoke_user_tokens(current_user_id)

        with DataInterface().edit_users() as users:
            active_user = users.get(current_user_id)
            if active_user is not None:
                if active_user.folder != user.folder:
                    raise RuntimeError("account identity changed during deletion")
                admin_count = sum(
                    1 for existing_user in users.root if existing_user.is_admin
                )
                if active_user.is_admin and admin_count <= 1:
                    raise RuntimeError("account became the last admin during deletion")
                users.remove(current_user_id)
    except Exception as error:
        log_event(
            "account",
            "account.delete_failed",
            level=logging.ERROR,
            user=current_user_id,
            reason="cleanup_failed",
            exc_info=error,
            error_type=type(error).__name__,
        )
        flask.flash('Account could not be deleted. Please try again.', category='error')
        return flask.redirect(flask.url_for('.delete_account'))

    log_event("account", "account.deleted", user=current_user_id)
    flask_login.logout_user()
    flask.flash('Your account has been deleted', category='info')
    return flask.redirect(flask.url_for('home'))

def _register_page(username: str = ''):
    return render_template('register.html', next=_return_address(), username=username)

def _reject_registration(username: str, reason: str, message: str, *, log_username: bool = True):
    """Show the form again with the username kept, so a mistake is easy to correct."""
    log_event(
        "account",
        "account.registration_rejected",
        level=logging.WARNING,
        user=username if username and log_username else None,
        reason=reason,
    )
    flask.flash(message, category='error')
    return _register_page(username), 400

@account_api.route('/register', methods=["GET", "POST"])
@limiter.limit(lambda: ConfigManager().rate_limits.register, methods=["POST"])
def register():
    if request.method == "GET":
        return _register_page()

    # Read as typed: _credential drops accented letters, which would register a different name.
    username = request.form.get('username', '')
    password = request.form.get('password', '')

    if not username or not password:
        return _reject_registration(username, "missing_credentials", 'Username and password are required')

    for field, value in (('Username', username), ('Password', password)):
        if not _VISIBLE_ASCII.fullmatch(value):
            return _reject_registration(
                username, "invalid_characters",
                f"{field} can't contain spaces or accented letters", log_username=False,
            )

    with DataInterface().edit_users() as users:
        if username in users:
            return _reject_registration(
                username, "already_exists", 'That username is taken. Please pick another.'
            )

        new_user = DataInterface().generate_new_user(username, password)
        users.add(new_user)
    log_event("account", "account.registered", user=username)

    flask_login.login_user(new_user, remember=True)

    return flask.redirect(_return_address() or flask.url_for('apps'))
