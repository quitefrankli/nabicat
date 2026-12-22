import json
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

import web_app.mcp.tools as mcp_tools


def _rpc(client, method, request_id=1, params=None):
    message = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        message["params"] = params
    return client.post("/mcp", json=message)


def _events(caplog, name):
    payloads = (json.loads(r.getMessage()) for r in caplog.records if r.getMessage().startswith("{"))
    return [payload for payload in payloads if payload.get("event") == name]


def test_anonymous_connector_session_pings_the_server(client, monkeypatch, caplog):
    sydney = ZoneInfo("Australia/Sydney")
    monkeypatch.setattr(mcp_tools, "_now", lambda: datetime(2026, 12, 12, 15, 42, tzinfo=sydney))

    response = _rpc(client, "initialize", params={
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "claude-ai", "version": "1.0"},
    })
    assert response.status_code == 200
    assert response.mimetype == "application/json"
    assert "Mcp-Session-Id" not in response.headers
    initialized = response.get_json()
    assert initialized["id"] == 1
    assert initialized["result"]["protocolVersion"] == "2025-06-18"
    assert "tools" in initialized["result"]["capabilities"]
    assert initialized["result"]["serverInfo"]["name"] == "nabicat"

    notified = client.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert notified.status_code == 202
    assert notified.get_data() == b""

    assert _rpc(client, "ping", request_id="p").get_json() == {"jsonrpc": "2.0", "id": "p", "result": {}}

    tools = _rpc(client, "tools/list", request_id=2).get_json()["result"]["tools"]
    ping = next(tool for tool in tools if tool["name"] == "ping")
    assert ping["description"]
    assert ping["inputSchema"]["type"] == "object"
    assert not ping["inputSchema"].get("required")

    with caplog.at_level(logging.INFO):
        called = _rpc(client, "tools/call", request_id=3, params={"name": "ping", "arguments": {}}).get_json()
    result = called["result"]
    assert called["id"] == 3
    assert result["isError"] is False
    text = result["content"][0]["text"]
    assert "pong" in text
    assert "3:42 pm, Saturday 12 December, Sydney time" in text
    assert [(e["app"], e["tool"], e["outcome"]) for e in _events(caplog, "mcp.tool.called")] == [("mcp", "ping", "ok")]


@pytest.mark.parametrize(("body", "status", "code"), [
    (b"{not json", 400, -32700),
    (b'[{"jsonrpc": "2.0", "id": 1, "method": "ping"}]', 400, -32600),
    (b'{"jsonrpc": "2.0", "id": 9, "method": "resources/list"}', 200, -32601),
    (b'{"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "does_not_exist"}}', 200, -32602),
    (b'{"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": []}}', 200, -32602),
    pytest.param(b"[" * 200_000, 400, -32700, id="deeply nested"),
])
def test_protocol_errors(client, caplog, body, status, code):
    with caplog.at_level(logging.INFO):
        response = client.post("/mcp", data=body, content_type="application/json")

    assert response.status_code == status
    payload = response.get_json()
    assert payload["error"]["code"] == code
    if status == 200:
        assert payload["id"] == 9
    assert [e["code"] for e in _events(caplog, "mcp.request.rejected")] == [code]


def test_no_event_stream_and_unknown_protocol_version(client):
    assert client.get("/mcp").status_code == 405

    result = _rpc(client, "initialize", params={"protocolVersion": "1999-01-01"}).get_json()["result"]
    assert result["protocolVersion"] == "2025-11-25"
