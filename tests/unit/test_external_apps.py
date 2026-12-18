import json
import logging
import re

import pytest

from web_app.config import ConfigManager


def _asset_urls(html: str) -> list[str]:
    stylesheets = re.findall(r'<link[^>]*rel="stylesheet"[^>]*href="([^"]+)"', html)
    scripts = re.findall(r'<script[^>]*src="([^"]+)"', html)
    return stylesheets + scripts


def _events(caplog, name: str) -> list[dict]:
    payloads = (json.loads(r.getMessage()) for r in caplog.records if r.getMessage().startswith("{"))
    return [payload for payload in payloads if payload.get("event") == name]


def test_missing_external_app_is_skipped_and_the_site_still_serves(monkeypatch, caplog):
    from web_app.app import create_app

    monkeypatch.setattr(ConfigManager(), "external_apps", {"/absent": "absent_external_app.web:blueprint"})
    with caplog.at_level(logging.INFO):
        client = create_app({"TESTING": True, "SECRET_KEY": "test-secret-key"}).test_client()

    assert _events(caplog, "external_app.skipped") == [{
        "app": "system", "event": "external_app.skipped", "ip": None, "user": None,
        "package": "absent_external_app", "prefix": "/absent", "reason": "not_installed",
    }]
    assert client.get("/absent/").status_code == 404
    assert client.get("/privacy").status_code == 200


def test_infer_is_served_publicly_under_its_prefix_without_nabicat_ui(client, caplog):
    pytest.importorskip("infer.web")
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
