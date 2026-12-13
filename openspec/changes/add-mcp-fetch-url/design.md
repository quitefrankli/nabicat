# Design

## Context

- `/mcp` (`web_app/mcp/`) is a hand-rolled, stateless JSON-RPC endpoint with a tool registry (`TOOLS`) and flat `mcp_*` settings in `ConfigManager`.
- `web_app/oauth.py` is an authorization code server hard-wired to one client, ChatGPT Actions (`config.gpt_actions`, credentials from `OAUTH_*` environment variables). Codes and tokens are hashed into Redis with TTLs; `bearer_user(scope)` guards the Actions API. It has no PKCE, no `resource` handling and no discovery documents.
- The admin-only proxy (`web_app/proxy/__init__.py`) holds private helpers that fetch public URLs safely: `resolve_web_target` validation, a connection pinned to the validated address, every redirect re-validated, and size and content-type limits.
- Claude connects to custom connectors from Anthropic's cloud. On a 401 it reads the protected resource metadata, then the authorization server metadata, and runs the authorization code flow with PKCE and a `resource` parameter. Its connector settings accept a client ID and secret under advanced settings. Its callback is `https://claude.ai/api/mcp/auth_callback`.

## Goals / Non-Goals

**Goals:**
- Claude can sign in to `/mcp` as a nabicat admin with standard MCP OAuth, and only then call any tool.
- One fetch implementation shared by the proxy and `fetch_url`, so the SSRF protections exist once.
- The ChatGPT Actions flow keeps its current behaviour and tests.

**Non-Goals:**
- Dynamic Client Registration or client ID metadata documents.
- Per-tool scopes or per-tool authorization.
- JavaScript rendering, PDFs or other binary content.

## Decisions

**Authorize the whole endpoint, not per tool.** MCP clients run OAuth when the transport returns 401. If `initialize` succeeded anonymously, Claude would never sign in and `fetch_url` could only fail. Requiring a token on every request is the only shape that reliably triggers Claude's sign-in, so `ping` is no longer public.

**A pre-registered MCP client, not Dynamic Client Registration.** Claude accepts a client ID and secret in the connector's advanced settings, so a static client is enough for a single-owner site. It avoids a public registration endpoint and storing clients. Alternative: DCR or client metadata documents, deferred until ChatGPT or another client needs it.

**Generalize `oauth.py` to a client registry.** Introduce an `OAuthClient` record (client ID, secret or secret hash, redirect URIs, scope, `require_pkce`, `admin_only`, consent template) and a lookup by client ID built from config:
- `gpt_actions`: today's `OAUTH_*` variables, Todoist read scope, no PKCE, the existing ChatGPT consent page;
- `mcp`: `MCP_OAUTH_CLIENT_ID` and `MCP_OAUTH_CLIENT_SECRET_HASH`, the `mcp` scope, PKCE required, admins only, a new MCP consent page, and redirect URIs that default to Claude's two callbacks (`claude.ai` and `claude.com`), overridable by `MCP_OAUTH_REDIRECT_URIS`.

Every branch that now reads `config.gpt_actions` reads the resolved client instead. Codes record the client ID, redirect URI, scope, code challenge and resource. Tokens record the client ID and scope, and consent is remembered per user and client. A ChatGPT token lacks the `mcp` scope, so `/mcp` rejects it with 403. Alternative considered: a second, separate OAuth module for MCP. Rejected because it would duplicate the code, token, refresh and revocation logic.

**Discovery documents in a prefix-less `well_known_api` blueprint in `oauth.py`.** It serves the authorization server metadata and the protected resource metadata, at the path-inserted URL and the root URL. All URLs derive from `ConfigManager.site_url` and `config.mcp.url_prefix`, so the debug server advertises its own origin when `SITE_URL` is set.

**Bearer check for `/mcp`.** Extend `bearer_user` with `challenge_metadata_url` and `require_admin` options rather than adding a second decorator. The MCP blueprint applies it in `before_request`, so no message is dispatched without a token. A 401 response carries `WWW-Authenticate: Bearer resource_metadata="…"`.

**Extract safe fetching into `web_app/web_fetch.py`.** Move `FetchedResponse`, the pinned adapter, request, body read and redirect loop out of the proxy. The entry point is `fetch_public(url, allowed_content_types) -> FetchedResponse`, which raises `WebFetchError`. Shared network limits move from `ProxyConfig` to a new `WebFetchConfig` (timeout, redirects, max bytes, chunk size, redirect codes, blocked metadata hosts, user agent). The proxy keeps its own allowed content types and maps `WebFetchError` to its current responses, so its behaviour and tests stay the same apart from patch targets.

**`fetch_url` result.**
- The tool reuses `fetch_public` with HTML and plain-text content types only.
- For HTML, it drops `script`, `style`, `noscript`, `template`, `svg`, `iframe`, `nav`, `header`, `footer` and `form` with BeautifulSoup, takes the title, and joins text lines with whitespace collapsed.
- The text is cut at `config.mcp.fetch_max_chars` (20 000) with a `[truncated]` notice.
- Statuses of 400 and above, `WebFetchError` and request exceptions become `isError: true` results with a short reason. Only a missing or non-string `url` is reported before any network access.
- Handlers keep returning text; the registry gains an error type (`ToolError`) that the dispatcher turns into `isError: true`.

**Group MCP settings into `MCPConfig`** (`config.mcp`: URL prefix, server name and version, protocol versions, ping timezone, scope, fetch content types and maximum characters). This replaces the flat `mcp_*` attributes, because the set is growing.

**Logging.**
- `mcp.tool.called` gains `outcome` codes (`ok`, `rejected_target`, `upstream_status`, `unsupported_content`, `fetch_failed`, `invalid_arguments`) and, for `fetch_url`, the target `hostname` only. Paths and query strings can carry personal data.
- OAuth events gain `client_id`.
- New events: `oauth.authorization_rejected` with reasons `pkce_required`, `invalid_target` and `not_admin`, and `mcp.request.unauthorized` with reasons `missing_token`, `invalid_token`, `insufficient_scope` and `not_admin`.

**Rate limiting.** Keep the global per-IP limit. Only admins can obtain tokens, and each fetch is bounded by timeout and size.

## Risks / Trade-offs

- [Claude's connector OAuth behaviour differs from the spec (e.g. probes the root metadata URL, omits `resource`)] → Serve both metadata URLs, treat `resource` as optional, and test against Claude on the debug server before release.
- [Breaking: the existing connector stops working at deploy] → Expected for a single user; reconnect as described in the migration plan.
- [Generalizing `oauth.py` regresses ChatGPT Actions] → Keep `tests/unit/test_actions_oauth.py` passing unchanged except for fixtures.
- [Admin token used to fetch harmful content into a conversation] → Text-only extraction, size and character limits, no JavaScript execution, and public targets only.
- [Pages that need JavaScript return little text] → Accepted; the tool says what it got, and Claude can fall back to search.

## Migration Plan

1. Before deploy, generate a client secret and add `MCP_OAUTH_CLIENT_ID` and `MCP_OAUTH_CLIENT_SECRET_HASH` (a werkzeug hash of the secret) to the server's `.env`. Keep the plaintext secret for step 3.
2. Deploy as usual. The old authless connector starts receiving 401s.
3. In claude.ai, remove the nabicat connector, add `https://nabicat.site/mcp` again, enter the client ID and secret under advanced settings, connect, and sign in and approve as an admin.
4. Rollback: revert the deploy. The old connector works again after it is re-added without credentials.
