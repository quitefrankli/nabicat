"""The map command turns downloaded request logs into a standalone page."""

import json
from datetime import datetime
from unittest.mock import MagicMock

import pytest
import requests
from bs4 import BeautifulSoup
from click.testing import CliRunner

from scripts import api_helper


def request_event(time, ip, path):
    return {
        "timestamp": datetime.fromisoformat(time).astimezone().isoformat(), "level": "INFO", "message": "",
        "traceback": "", "fields": {"event": "request.started", "ip": ip, "path": path},
    }


@pytest.fixture
def run_map(monkeypatch, tmp_path):
    """Serve two pages of logs, locate every IP asked about, and return the page and the calls made."""
    pages = [
        {"next_cursor": "older", "events": [
            request_event("2026-05-12T12:05:00", "1.1.1.1", "/loft/dogs"),
            request_event("2026-05-12T10:45:00", "8.8.8.8", "/loft/cats"),
            request_event("2026-05-12T10:30:00", "127.0.0.1", "/loft/cats"),
        ]},
        {"next_cursor": None, "events": [
            request_event("2026-05-12T10:15:00", "8.8.8.8", "/loft/cats"),
            request_event("2026-05-12T10:10:00", "9.9.9.9", None),
            request_event("2026-05-12T10:05:00", "1.145.63.44", "/metrics/"),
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
            "proxy": False, "hosting": True,
        } for ip in json])

    monkeypatch.setattr(api_helper, "send_request", send)
    monkeypatch.setattr(requests, "post", locate)
    output = tmp_path / "map.html"

    def run(*args):
        result = CliRunner().invoke(api_helper.cli, ["map", "-o", str(output), *args])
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
    assert {point["ip"]: point["count"] for point in data["points"]} == {
        "8.8.8.8": 2, "1.1.1.1": 1, "9.9.9.9": 1, "1.145.63.44": 1,
    }
    assert data["series"]["bucket"] == "hour"
    assert [point["count"] for point in data["series"]["points"]] == [5, 0, 1]
    assert data["series"]["points"][0]["ips"][0] == {"ip": "8.8.8.8", "count": 2}
    assert [stat.string for stat in page.select(".map-stat strong")] == ["5", "4", "6"]
    # Text from the location service cannot break out of the embedded data.
    assert "alert(1)" not in "".join(script.text for script in page.select("script:not(#map-data)"))
    assert run_map.output.stat().st_mode & 0o777 == 0o600


def test_map_filters_paths_and_ips(run_map):
    _, data, _, located = run_map("--path", "/loft/*", "--exclude-ip", "1.1.*", "--interval", "day")

    assert located == ["8.8.8.8"]
    assert data["series"]["bucket"] == "day"
    assert [point["count"] for point in data["series"]["points"]] == [3]


def test_map_reports_a_failed_lookup_without_writing_a_page(run_map, monkeypatch):
    monkeypatch.setattr(requests, "post", MagicMock(side_effect=requests.ConnectionError))
    result = CliRunner().invoke(api_helper.cli, ["map", "-o", str(run_map.output)])
    assert result.exit_code == 1
    assert "Could not locate client IPs (ConnectionError)" in result.output
    assert not run_map.output.exists()
