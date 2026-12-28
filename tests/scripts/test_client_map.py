"""The map command turns downloaded request logs into a standalone page that separates people from bots."""

import json
from datetime import datetime
from unittest.mock import MagicMock

import pytest
import requests
from bs4 import BeautifulSoup
from click.testing import CliRunner

from scripts import api_helper

HOSTING_IPS = {"45.33.32.156", "159.89.1.1", "159.89.2.2"}


def request_events(ip, *paths, route="/known", user=None):
    return [{
        "timestamp": datetime(2026, 5, 12, 10).astimezone().isoformat(), "level": "INFO", "message": "",
        "traceback": "",
        "fields": {"event": "request.started", "ip": ip, "path": path, "route": route, "user": user},
    } for path in paths]


@pytest.fixture
def run_map(monkeypatch, tmp_path):
    """Serve two pages of logs and return the written page, its data and the calls made."""
    pages = [
        {"next_cursor": "older", "events": [
            *request_events("1.1.1.1", "/loft/dogs", "/loft/static/loft.css"),
            # A returning browser has its assets cached and only checks the service worker.
            *request_events("1.145.63.44", "/", "/service-worker.js"),
            *request_events("127.0.0.1", "/"),
            *request_events("159.89.1.1", "/todoist/", user="alice"),
        ]},
        {"next_cursor": None, "events": [
            *request_events("1.1.1.1", None, route="/file_store/<path:path>"),
            *request_events("8.8.8.8", "/admin", "/login.php", "/x", route=None),
            *request_events("9.9.9.9", "/robots.txt", "/"),
            *request_events("45.33.32.156", "/"),
            # People: a VPN, a lone odd visit, and a browser trying missing pages and icons.
            *request_events("159.89.2.2", "/", "/static/style.css"),
            *request_events("203.50.2.71", "/"),
            *request_events("61.9.194.49", "/a", "/b", "/c", "/static/x", route=None),
            *request_events("139.130.4.5", "/favicon.ico", "/apple-touch-icon.png", "/apple-touch-icon-precomposed.png",
                            route=None),
        ]},
    ]
    log_queries, located = [], []

    def send(endpoint, payload, **kwargs):
        assert endpoint == "api/logs"
        log_queries.append(dict(payload))
        response = MagicMock()
        response.__enter__.return_value = response
        response.json.return_value = pages.pop(0)
        return response

    def locate(url, json, **kwargs):
        located.extend(json)
        return MagicMock(json=lambda: [{
            "status": "success", "query": ip, "country": "Australia", "regionName": "NSW", "city": "Sydney",
            "lat": -33.8, "lon": 151.2, "isp": "</script><script>alert(1)</script>",
            "proxy": False, "hosting": ip in HOSTING_IPS,
        } for ip in json])

    monkeypatch.setattr(api_helper, "send_request", send)
    monkeypatch.setattr(requests, "post", locate)
    output = tmp_path / "map.html"

    def run():
        result = CliRunner().invoke(api_helper.cli, ["map", "-o", str(output)])
        assert result.exit_code == 0, result.output
        page = BeautifulSoup(output.read_text(), "html.parser")
        return page, json.loads(page.select_one("#map-data").string), log_queries, located

    run.output = output
    return run


def test_map_covers_every_page_of_request_logs(run_map):
    page, data, log_queries, located = run_map()

    assert log_queries[0]["event"] == "request.started"
    assert log_queries[1]["cursor"] == "older"
    assert "127.0.0.1" not in located
    visitor = next(visitor for visitor in data["visitors"] if visitor["ip"] == "1.1.1.1")
    assert [data["paths"][index] for _, index in visitor["hits"]] == [
        "/loft/dogs", "/loft/static/loft.css", "/file_store/<path:path>",
    ]
    # Text from the location service cannot break out of the embedded data.
    assert "alert(1)" not in "".join(script.text for script in page.select("script:not(#map-data)"))
    assert run_map.output.stat().st_mode & 0o777 == 0o600


def test_map_calls_a_visitor_a_bot_only_on_combined_evidence(run_map):
    _, data, _, _ = run_map()

    assert {visitor["ip"]: visitor["signs"] for visitor in data["visitors"] if visitor["bot"]} == {
        "8.8.8.8": ["Never loaded styles or scripts", "Mostly tried pages that don't exist"],
        "9.9.9.9": ["Never loaded styles or scripts", "Read robots.txt"],
        "45.33.32.156": ["Never loaded styles or scripts", "Comes from a hosting provider"],
    }
    assert {visitor["ip"] for visitor in data["visitors"] if not visitor["bot"]} == {
        "1.1.1.1", "1.145.63.44", "159.89.1.1", "159.89.2.2", "203.50.2.71", "61.9.194.49", "139.130.4.5",
    }


def test_map_reports_a_failed_lookup_without_writing_a_page(run_map, monkeypatch):
    monkeypatch.setattr(requests, "post", MagicMock(side_effect=requests.ConnectionError))
    result = CliRunner().invoke(api_helper.cli, ["map", "-o", str(run_map.output)])
    assert result.exit_code == 1
    assert "Could not locate client IPs (ConnectionError)" in result.output
    assert not run_map.output.exists()
