# Tasks

## 1. Configuration

- [x] 1.1 Add `mcp_url_prefix` (`/mcp`), `mcp_server_name`, `mcp_server_version`, `mcp_protocol_versions` (newest first) and `mcp_ping_timezone` (`Australia/Sydney`) to `ConfigManager`; verify `uv run --locked pytest tests/unit/test_config.py -q` passes

## 2. MCP endpoint and ping tool

- [x] 2.1 Create `web_app/mcp/tools.py` with a tool registry and the `ping` tool (voice-friendly description, empty object input schema, one-sentence text with "pong" and Sydney time); verified by the end-to-end test in 2.4
- [x] 2.2 Create `web_app/mcp/__init__.py` with the CSRF-exempt `mcp_api` blueprint: POST dispatcher for `initialize`, notifications (202), `ping`, `tools/list`, `tools/call`; JSON-RPC errors -32700/-32600/-32601/-32602; GET 405; `log_event` for `mcp.tool.called` and `mcp.request.rejected` without bodies or arguments; verified by 2.4
- [x] 2.3 Register `mcp_api` in `blueprint_registration.py`; verify `POST /mcp` resolves in the Flask test client (covered by 2.4)
- [x] 2.4 Add `tests/unit/test_mcp.py`: one end-to-end flow (`initialize` → `notifications/initialized` → `tools/list` → `tools/call ping`, anonymous, asserting Sydney time via a frozen clock) plus a parametrised test of the error scenarios (invalid JSON, batch, unknown method, unknown tool, GET 405, unsupported protocol version); verify `uv run --locked pytest tests/unit/test_mcp.py -q` passes

## 3. Integration check

- [x] 3.1 Run `uv run --locked pytest tests/unit -q -m "not ffmpeg"` and verify it passes
- [x] 3.2 Start the debug server (port 12345, separate data root and `REDIS_URL`) and verify with curl that `initialize` and `tools/call ping` return the expected JSON

## Workflow follow-up

- After deploy, add `https://<domain>/mcp` as a custom connector in claude.ai and ask Claude to ping the server, typed and then in voice; record the voice outcome.
- Archive the change once verified.
