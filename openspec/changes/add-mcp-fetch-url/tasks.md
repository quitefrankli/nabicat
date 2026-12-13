# Tasks

## 1. Configuration

- [ ] 1.1 Replace the flat `mcp_*` attributes with an `MCPConfig` dataclass at `config.mcp` (URL prefix, server name and version, protocol versions, ping timezone, `scope`, fetch content types, `fetch_max_chars`, and `client_id`/`client_secret_hash`/`redirect_uris` read from `MCP_OAUTH_*` with Claude's two callbacks as the default redirect URIs); update `web_app/mcp/` to read it; verify `uv run --locked pytest tests/unit/test_mcp.py tests/unit/test_config.py -q` passes
- [ ] 1.2 Add `WebFetchConfig` at `config.web_fetch` with the network limits moved from `ProxyConfig` (timeout, redirects, max bytes, chunk size, redirect codes, blocked metadata hostnames, user agent); `ProxyConfig` keeps its allowed content types; verified with 2.1

## 2. Shared safe fetching

- [ ] 2.1 Move the proxy's fetch helpers into `web_app/web_fetch.py` with `fetch_public(url, allowed_content_types)` raising `WebFetchError`; make the proxy call it and map errors as before; point the proxy tests' patch targets at the new module; verify `uv run --locked pytest tests/unit/test_proxy_security.py -q` passes with unchanged assertions

## 3. OAuth for MCP clients

- [ ] 3.1 Introduce the `OAuthClient` registry in `web_app/oauth.py` (ChatGPT Actions and MCP clients) and route authorize, token, refresh, revoke and consent through the resolved client; codes and tokens record `client_id`; consent is keyed per user and client; verify `uv run --locked pytest tests/unit/test_actions_oauth.py -q` passes
- [ ] 3.2 Add PKCE (`S256`, required for the MCP client), `resource` validation (`invalid_target`) and the admin-only rule to authorize and token exchange, with the `oauth.authorization_rejected` and `oauth.token_exchange_rejected` reasons from the design; add the MCP consent template; verified by 3.4
- [ ] 3.3 Add the prefix-less `well_known_api` blueprint serving authorization server metadata and protected resource metadata (path-inserted and root URLs), register it, and extend `bearer_user` with `challenge_metadata_url` and `require_admin`; verified by 3.4
- [ ] 3.4 Add `tests/unit/test_mcp_oauth.py`: one end-to-end test that discovers metadata from a 401 on `/mcp`, signs in an admin, approves consent, exchanges the code with PKCE, calls `/mcp` `initialize` and `tools/call ping`, refreshes (old refresh token rejected), revokes and gets 401; plus a parametrised test of the rejections (missing or `plain` code challenge, wrong verifier, foreign `resource`, unregistered redirect URI, wrong secret, non-admin user, demoted admin's token, ChatGPT token on `/mcp`); verify `uv run --locked pytest tests/unit/test_mcp_oauth.py -q` passes

## 4. Authorized MCP endpoint

- [ ] 4.1 Guard every `/mcp` request with the MCP bearer check (401 with `resource_metadata` challenge, 403 for wrong scope or non-admin) and log `mcp.request.unauthorized`; give `tests/unit/test_mcp.py` an authorized-client fixture and add the anonymous-401 scenario; verify `uv run --locked pytest tests/unit/test_mcp.py -q` passes

## 5. fetch_url tool

- [ ] 5.1 Add `ToolError` to the tool registry and have the dispatcher return `isError: true` results for it; add `fetch_url` (schema requiring `url`, link-reading description, `https` default for bare hosts, HTML-to-text with title and final URL, `[truncated]` notice at `fetch_max_chars`, error reasons and `mcp.tool.called` outcomes with hostname only); verified by 5.2
- [ ] 5.2 Add `fetch_url` tests to `tests/unit/test_mcp.py` with the network mocked at `web_app.web_fetch`: HTML page (title, final URL after redirect, text without script or tags), bare host defaulting to `https`, truncation, and a parametrised set of errors (loopback, metadata address, redirect to private address, `file:` scheme, 404, PDF content, missing `url`); verify `uv run --locked pytest tests/unit/test_mcp.py -q` passes

## 6. Integration check

- [ ] 6.1 Run `uv run --locked pytest tests/unit -q -m "not ffmpeg"` and verify it passes
- [ ] 6.2 Start the debug server (port 12345, separate data root and `REDIS_URL`, test MCP client credentials) and verify with curl that `/mcp` returns 401 with the metadata challenge, both metadata documents are served, and with a token from the full flow `tools/call fetch_url` on `https://example.com` returns its title and text

## Workflow follow-up

- Add `MCP_OAUTH_CLIENT_ID` and `MCP_OAUTH_CLIENT_SECRET_HASH` to the server's `.env` before deploying.
- After deploy, re-add the connector in claude.ai with the client ID and secret, sign in as an admin, then ask Claude to open a specific link, typed and in voice.
- Archive the change once verified.
