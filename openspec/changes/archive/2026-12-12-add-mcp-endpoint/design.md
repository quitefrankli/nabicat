# Design

## Context

nabicat is a Flask app under gunicorn with several sync worker processes; cross-request state must live in Redis. `web_app/oauth.py` already runs a single-client OAuth server for ChatGPT Actions, but it lacks PKCE and the discovery metadata MCP clients expect, so it is not used here (see proposal.md, out of scope). A global Flask-Limiter default (3 requests/second per IP) applies to every route. Claude calls custom connectors from Anthropic's cloud, not from the user's device.

## Goals / Non-Goals

**Goals:**
- A minimal, correct MCP server that Claude's connector UI accepts and can call.
- A tool registry shape that later tools (and later auth) slot into without restructuring.

**Non-Goals:**
- SSE streams, server-initiated requests, resumability, sessions.
- Resources, prompts, completions, logging or other MCP capabilities.
- Authentication (next change, together with the first data-touching tool).

## Decisions

**Hand-rolled JSON-RPC in a Flask blueprint, not the `mcp` Python SDK.** The SDK's HTTP transport is ASGI (Starlette); mounting it means running an ASGI stack beside the WSGI app or switching gunicorn worker classes. The stateless subset needed here is five methods and a few error codes, roughly 100 lines. Alternative considered: SDK via `a2wsgi` — rejected as more moving parts than the protocol code it saves. Revisit if streaming or server-to-client requests become necessary.

**Stateless, JSON-only Streamable HTTP.** Every POST is self-contained, no `Mcp-Session-Id` is issued, and responses are `application/json`, never SSE. This works across sync workers with no Redis state, and the spec permits servers that never stream. `GET /mcp` returns 405, which the transport defines as "no server stream offered".

**Module layout.** `web_app/mcp/__init__.py` defines `mcp_api` (prefix `ConfigManager().mcp_url_prefix`, CSRF-exempt), the dispatcher, and the error helper. `web_app/mcp/tools.py` holds a small registry: each tool is a name, description, input schema and a handler returning text. `tools/list` and `tools/call` are driven entirely by that registry, so adding a tool is one entry.

**Protocol version negotiation.** `ConfigManager.mcp_protocol_versions` lists supported versions newest first (`2025-11-25`, `2025-06-18`, `2025-03-26`). The server echoes the client's version when listed, otherwise the first entry, per the MCP lifecycle rules. The stateless subset used here does not differ between these versions.

**Ping wording for voice.** The tool text is one plain sentence, e.g. "pong — nabicat is up. Server time is 3:42 pm, Saturday 12 December, Sydney time.", using `zoneinfo` with `ConfigManager.mcp_ping_timezone = "Australia/Sydney"`. The tool description names natural phrasings ("ping the server", "is nabicat up") so Claude picks it from speech.

**Logging.** No route changes state, so the auditing rule for state-changing routes does not apply; the central request events already cover each POST. Each `tools/call` still logs `mcp.tool.called` (app `mcp`, `tool`, `outcome`) via `log_event`, and protocol errors log `mcp.request.rejected` with the JSON-RPC `code` — never request bodies or arguments.

**Rate limiting.** Keep the global per-IP default. All connector traffic arrives from Anthropic's egress IPs, but a single conversation issues only a few requests per turn; a per-route limit can be added if connector traffic grows.

**Origin header.** The MCP transport asks servers to validate `Origin` against DNS rebinding, which targets servers bound to localhost. This endpoint is public, unauthenticated and stateless, so validation adds nothing yet; it is revisited with authentication.

## Risks / Trade-offs

- [Voice mode may not load custom connectors (open upstream reports)] → Typed chat still works; this change is the test case for voice and needs no server change if Anthropic fixes it.
- [Hand-rolled protocol drifts from future MCP versions] → Negotiation falls back to listed versions; the end-to-end test pins the handshake; switch to the SDK if the surface grows.
- [Public endpoint becomes a target] → It exposes only the server time and is under the global rate limit; any data-touching tool must land with authentication.

## Migration Plan

Deploy normally. After deploy, add `https://<domain>/mcp` as a custom connector in claude.ai, enable it in a chat, and ask Claude to ping the server, first typed, then in voice. Rollback: remove the connector and revert the blueprint registration.
