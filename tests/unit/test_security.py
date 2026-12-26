"""Tests for security fixes: path traversal, CSRF, ProxyFix, log redaction"""

import io
import json
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from web_app.users import User, UsersFile


@pytest.fixture
def csrf_client(app):
    app.config['WTF_CSRF_ENABLED'] = True
    return app.test_client()


class TestCSRFProtection:
    """State-changing POST endpoints should reject requests without CSRF token"""

    def test_post_without_csrf_token_rejected(self, csrf_client):
        with csrf_client.session_transaction() as sess:
            sess['_user_id'] = 'admin'

        response = csrf_client.post('/metrics/new', data={'name': 'test', 'type': 'counter'})
        assert response.status_code == 400

    @pytest.mark.parametrize('url', [
        '/metrics/delete?metric_id=1',
        '/todoist/goal/delete?goal_id=1',
        '/todoist/goal/fail?goal_id=1',
        '/account/logout',
    ])
    def test_state_changing_routes_need_post_with_csrf_token(self, csrf_client, auth_loader, url):
        """A cross-site link or image can only send a GET, and a forged POST lacks the token."""
        user = auth_loader(User.create(username='victim', password='pass', folder='vf'))
        with csrf_client.session_transaction() as sess:
            sess['_user_id'] = user.get_id()

        assert csrf_client.get(url).status_code == 405
        assert csrf_client.post(url).status_code == 400
        with csrf_client.session_transaction() as sess:
            assert sess['_user_id'] == user.get_id()


class TestFormUsernameGrantsNoAccess:
    """Naming a user in a form field must never authenticate the request as them."""

    @pytest.mark.parametrize('method, url', [
        ('get', '/dev/'),
        ('post', '/proxy/browse'),
        ('get', '/metrics/'),
    ])
    @patch('web_app.auth.DataInterface')
    def test_form_username_is_not_a_login(self, mock_di, client, method, url):
        admin = User.create(username='admin', password='pass', folder='af', is_admin=True)
        mock_di.return_value.load_users.return_value = {admin.id: admin}

        response = getattr(client, method)(url, data={'username': 'admin'})

        assert response.status_code == 302
        assert '/account/login' in response.location


class TestLoginCookiesAndRedirects:
    @pytest.fixture
    def login(self, client):
        user = User.create(username='alice', password='pass', folder='af')
        with patch('web_app.auth.DataInterface') as mock_di:
            mock_di.return_value.load_users.return_value = {user.id: user}
            yield lambda next_url=None: client.post(
                '/account/login',
                data={'username': 'alice', 'password': 'pass'}
                | ({'next': next_url} if next_url is not None else {}),
            )

    def test_remember_cookie_is_secure_httponly_and_lax(self, login):
        cookies = login().headers.getlist('Set-Cookie')
        remember = next(c for c in cookies if c.startswith('remember_token='))
        assert 'Secure' in remember
        assert 'HttpOnly' in remember
        assert 'SameSite=Lax' in remember

    @pytest.mark.parametrize('next_url', [
        '//evil.com', '/\\evil.com', '/\t/evil.com', '/\n/evil.com', 'https://evil.com',
    ])
    def test_login_refuses_off_site_next(self, login, next_url):
        response = login(next_url)
        assert response.status_code == 302
        assert response.location == '/apps'

    def test_login_follows_local_next(self, login):
        assert login('/metrics/?tab=1').location == '/metrics/?tab=1'


class TestAPIAdminOnly:
    """API endpoints (push/pull/delete/list) should require admin"""

    @patch('web_app.api_auth.DataInterface')
    def test_api_push_rejects_non_admin(self, mock_di, client):
        non_admin = User.create(
            username='user',
            password='pass',
            folder='uf',
            is_admin=False,
        )
        from web_app.api_auth import issue_api_token

        mock_di.return_value.load_users.return_value = UsersFile(root=[non_admin])
        with client.application.app_context():
            token = issue_api_token(non_admin)
        response = client.post('/api/push', data=b'test', query_string={'name': 'test.txt'}, headers={
            'Authorization': f'Bearer {token}', 'Content-Type': 'application/octet-stream',
        })
        assert response.status_code == 403
        assert 'Admin access required' in response.get_json().get('error', '')


class TestEncryptedRequestDecompression:
    def _encrypt(self, public_pem: str, plaintext: bytes) -> dict:
        import base64
        import gzip
        import os
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        public_key = serialization.load_pem_public_key(public_pem.encode())
        aes_key, nonce = AESGCM.generate_key(bit_length=256), os.urandom(12)
        encrypted_key = public_key.encrypt(aes_key, padding.OAEP(
            mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None,
        ))
        encrypted_data = AESGCM(aes_key).encrypt(nonce, gzip.compress(plaintext), None)
        b64 = lambda data: base64.b64encode(data).decode()
        return {'encrypted_key': b64(encrypted_key), 'encrypted_data': b64(encrypted_data), 'nonce': b64(nonce)}

    def test_oversized_decompressed_body_is_refused(self, client):
        from web_app.auth import decode_decrypt_decompress, generate_ephemeral_keypair
        from web_app.config import ConfigManager
        from web_app.errors import APIError

        limit = ConfigManager().encrypted_request_max_bytes
        bomb = b'{"x": "' + b'a' * (limit * 50) + b'"}'

        with client.application.app_context():
            session_id, public_pem = generate_ephemeral_keypair()
            with pytest.raises(APIError, match='too large'):
                decode_decrypt_decompress(self._encrypt(public_pem, bomb) | {'session_id': session_id})

            session_id, public_pem = generate_ephemeral_keypair()
            payload = self._encrypt(public_pem, b'{"name": "ok"}') | {'session_id': session_id}
            assert decode_decrypt_decompress(payload) == {'name': 'ok'}


class TestResponseHardening:
    def test_pages_carry_security_headers(self, client):
        headers = client.get('/account/login').headers
        assert headers['Strict-Transport-Security'].startswith('max-age=')
        assert headers['X-Content-Type-Options'] == 'nosniff'
        assert headers['X-Frame-Options'] == 'DENY'
        assert "frame-ancestors 'none'" in headers['Content-Security-Policy']

    @pytest.mark.parametrize('method, url', [
        ('post', '/mcp'),
        ('post', '/api/token'),
        ('post', '/account/login'),
    ])
    def test_oversized_body_is_refused_before_it_is_read(self, client, method, url):
        from web_app.config import ConfigManager

        body = b'x' * (ConfigManager().request_max_bytes + 1)
        response = getattr(client, method)(url, data=body, content_type='application/json')
        assert response.status_code == 413

    def test_upload_route_accepts_more_than_the_default_cap(self, client, auth_loader, unlocked_keyholder):
        from web_app.config import ConfigManager

        user = auth_loader(User.create(username='uploader', password='pass', folder='uf'))
        with client.session_transaction() as sess:
            sess['_user_id'] = user.get_id()
        padding = io.BytesIO(b'x' * (ConfigManager().request_max_bytes + 1))

        response = client.post('/tubio/upload', data={'other': (padding, 'pad.bin')})

        # The body was read and the route ran: it rejects the missing audio file.
        assert response.status_code == 302


    @pytest.mark.parametrize('url, status', [
        ('/loft/new', 413), ('/loft/cats/tabby/edit', 413), ('/tubio/upload', 413),
        # Streamed by nginx, so visitors are sent to log in whatever the size.
        ('/file_store/upload', 302),
    ])
    def test_anonymous_upload_is_refused_before_the_body_is_read(self, app, url, status):
        """CSRF protection parses the form before the login check runs."""
        from web_app.config import ConfigManager

        app.config['WTF_CSRF_ENABLED'] = True
        stream = io.BytesIO(b'x' * (ConfigManager().request_max_bytes + 1))
        response = app.test_client().post(url, input_stream=stream, headers={
            'Content-Type': 'multipart/form-data; boundary=x',
        })
        assert response.status_code == status
        assert stream.tell() == 0


class TestReregisteredUsername:
    def test_old_logins_do_not_open_the_new_account(self, app, unlocked_keyholder):
        credentials = {'username': 'alice', 'password': 'first'}
        first = app.test_client()
        first.post('/account/register', data=credentials)
        token = first.post('/api/token', json=credentials).get_json()['access_token']
        assert first.get('/metrics/').status_code == 200
        kept = [first.get_cookie(name) for name in ('session', 'remember_token')]
        first.post('/account/delete', data={'password': 'first'})
        assert app.test_client().post(
            '/account/register', data={'username': 'alice', 'password': 'second'},
        ).location.endswith('/apps')

        for cookie in kept:
            stale = app.test_client()
            stale.set_cookie(cookie.key, cookie.value)
            assert '/account/login' in stale.get('/metrics/').location
        # A live token of a non-admin would get 403.
        response = app.test_client().post('/api/list', json={}, headers={'Authorization': f'Bearer {token}'})
        assert response.status_code == 401


def test_login_is_remembered_for_the_configured_lifetime(client):
    from web_app.config import ConfigManager

    client.post('/account/register', data={'username': 'alice', 'password': 'pass'})
    remaining = client.get_cookie('remember_token').expires - datetime.now(timezone.utc)
    assert abs(remaining - ConfigManager().session_lifetime) < timedelta(minutes=1)


def test_malformed_webhook_credentials_are_rejected(client):
    response = client.post('/api/update', json={'ref': 'refs/heads/main'}, headers={
        'X-GitHub-Event': 'push', 'Authorization': 'Basic /w==',
    })
    assert response.status_code == 400


def test_forwarded_header_cannot_forge_the_logged_ip(client, caplog):
    caplog.set_level('INFO')
    client.get('/apps', headers={'X-Forwarded-For': '6.6.6.6, 9.9.9.9'})
    started = [json.loads(r.getMessage()) for r in caplog.records if '"request.started"' in r.getMessage()]
    assert [event['ip'] for event in started] == ['9.9.9.9']


class TestRateLimits:
    @pytest.fixture
    def limited_app(self, _isolated_runtime, unlocked_keyholder):
        from web_app.app import create_app

        return create_app({
            'TESTING': True, 'SECRET_KEY': 'test-secret-key', 'SESSION_COOKIE_SECURE': False,
            'WTF_CSRF_ENABLED': False, 'RATELIMIT_ENABLED': True, 'RATELIMIT_STORAGE_URI': 'memory://',
        })

    @staticmethod
    def _logged_in(app, user):
        client = app.test_client()
        with client.session_transaction() as sess:
            sess['_user_id'] = user.get_id()
        return client

    @pytest.fixture
    def users(self, monkeypatch):
        from web_app.auth import login_manager

        users = {name: User.create(username=name, password='pass', folder=f'{name}-f') for name in ('alice', 'bob')}
        monkeypatch.setattr(login_manager, '_user_callback', {user.get_id(): user for user in users.values()}.get)
        return users

    def test_quick_reloads_of_a_page_are_not_limited(self, limited_app, users):
        client = self._logged_in(limited_app, users['alice'])
        assert [client.get('/todoist/').status_code for _ in range(10)] == [200] * 10

    def test_users_sharing_an_ip_have_their_own_limits(self, limited_app, users, monkeypatch):
        from web_app.config import ConfigManager

        monkeypatch.setattr(ConfigManager().rate_limits, 'default', '2 per minute')
        alice, bob = (self._logged_in(limited_app, users[name]) for name in ('alice', 'bob'))
        assert [alice.get('/todoist/').status_code for _ in range(3)] == [200, 200, 429]
        assert bob.get('/todoist/').status_code == 200

    def test_sensitive_routes_keep_tight_limits(self, limited_app):
        from web_app.config import ConfigManager

        allowed = int(ConfigManager().rate_limits.api_handshake.split()[0])
        client = limited_app.test_client()
        codes = [client.post('/api/handshake').status_code for _ in range(allowed + 1)]
        assert codes[:-1] == [200] * allowed
        assert codes[-1] == 429


class TestPasswordThrottle:
    @patch('web_app.auth.DataInterface')
    def test_failures_on_one_route_lock_out_every_password_route(self, mock_di, client):
        from web_app.config import ConfigManager

        user = User.create(username='alice', password='right', folder='af')
        mock_di.return_value.load_users.return_value = {user.id: user}
        login = lambda password: client.post('/account/login', data={'username': 'alice', 'password': password})  # noqa: E731

        for _ in range(ConfigManager().rate_limits.password_failures_per_user):
            login('wrong')

        assert login('right').location.endswith('/account/login')
        with client.session_transaction() as sess:
            assert '_user_id' not in sess
        token = client.post('/api/token', json={'username': 'alice', 'password': 'right'})
        assert token.status_code == 429

    @patch('web_app.auth.DataInterface')
    def test_a_correct_password_clears_the_username_count(self, mock_di, client):
        from web_app.config import ConfigManager

        user = User.create(username='alice', password='right', folder='af')
        mock_di.return_value.load_users.return_value = {user.id: user}
        login = lambda password: client.post('/account/login', data={'username': 'alice', 'password': password})  # noqa: E731

        for _ in range(ConfigManager().rate_limits.password_failures_per_user - 1):
            login('wrong')
        assert login('right').location.endswith('/apps')
        client.post('/account/logout')
        login('wrong')
        assert login('right').location.endswith('/apps')
