import json
import logging
import re


def _asset_urls(html: str) -> list[str]:
    stylesheets = re.findall(r'<link[^>]*rel="stylesheet"[^>]*href="([^"]+)"', html)
    scripts = re.findall(r'<script[^>]*src="([^"]+)"', html)
    return stylesheets + scripts


def test_infer_is_served_publicly_under_its_prefix_without_nabicat_ui(client, caplog):
    with caplog.at_level(logging.INFO):
        response = client.get("/infer/?comparison=scroll-story")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "private AI for private data" in html
    assert "navbar" not in html

    assets = _asset_urls(html)
    assert assets
    for url in assets:
        assert url.startswith("/infer/static/"), url
        assert client.get(url).status_code == 200, url

    switcher = re.search(r'<form class="switcher"[^>]*action="([^"]+)"', html)
    assert switcher and switcher.group(1) == "/infer/"
    assert 'value="scroll-story" selected' in html

    completed = [
        payload
        for payload in (json.loads(r.getMessage()) for r in caplog.records if r.getMessage().startswith("{"))
        if payload.get("event") == "request.completed" and payload.get("path") == "/infer/"
    ]
    assert [payload["app"] for payload in completed] == ["infer"]
    assert completed[0]["user"] is None


def _login(client, auth_loader, *, admin: bool):
    from web_app.users import User

    user = auth_loader(User(username="someone", password="pw", folder="someone_folder", is_admin=admin))
    with client.session_transaction() as session:
        session["_user_id"] = user.id


def test_jhunt_requires_login(client):
    import pytest
    pytest.importorskip("jhunt")
    response = client.get("/jhunt/")
    assert response.status_code == 302
    assert response.headers["Location"].startswith("/account/login")


def test_jhunt_refuses_non_admins(client, auth_loader):
    import pytest
    pytest.importorskip("jhunt")
    _login(client, auth_loader, admin=False)
    assert client.get("/jhunt/").status_code == 302
    assert client.post("/jhunt/chat", json={"message": "hi"}, headers={"X-JHunt": "1"}).status_code == 403


def test_jhunt_serves_its_own_ui_to_the_admin(client, auth_loader, caplog):
    import pytest
    pytest.importorskip("jhunt")
    from web_app.config import ConfigManager

    _login(client, auth_loader, admin=True)
    with caplog.at_level(logging.INFO):
        response = client.get("/jhunt/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "JHunt" in html and "navbar" not in html
    for url in _asset_urls(html):
        assert url.startswith("/jhunt/static/"), url
        assert client.get(url).status_code == 200, url
    assert (ConfigManager().jhunt_data_dir / "jhunt.sqlite").exists()
    completed = [
        payload
        for payload in (json.loads(r.getMessage()) for r in caplog.records if r.getMessage().startswith("{"))
        if payload.get("event") == "request.completed" and payload.get("path") == "/jhunt/"
    ]
    assert [payload["app"] for payload in completed] == ["jhunt"]


def test_jhunt_writes_use_its_own_csrf_protection(app, auth_loader):
    import pytest
    pytest.importorskip("jhunt")
    app.config["WTF_CSRF_ENABLED"] = True
    client = app.test_client()
    _login(client, auth_loader, admin=True)
    # No JHunt header: refused, even for the admin.
    assert client.post("/jhunt/chat", json={"message": "hi"}).status_code == 403
    # JHunt's header and no nabicat CSRF token: accepted.
    response = client.post("/jhunt/chat", json={"message": "hi"}, headers={"X-JHunt": "1"})
    assert response.status_code == 200, response.get_data(as_text=True)


def test_home_links_jhunt_for_admins_only(client, auth_loader):
    import pytest
    pytest.importorskip("jhunt")

    _login(client, auth_loader, admin=False)
    assert 'href="/jhunt/"' not in client.get("/").get_data(as_text=True)
    _login(client, auth_loader, admin=True)
    assert 'href="/jhunt/"' in client.get("/").get_data(as_text=True)
