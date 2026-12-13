# Proposal

## Why

In voice chat, Claude can run a web search but cannot open a specific link, so it cannot read a page the user names. A nabicat `fetch_url` tool fills that gap. Fetching arbitrary URLs from nabicat's server must not be available to the public, so the MCP endpoint needs a real sign-in first: the OAuth support deferred by `add-mcp-endpoint`.

## What Changes

- Add a `fetch_url` MCP tool that takes a public `http(s)` URL and returns the page's title, final URL and readable text, trimmed to a size suitable for a conversation.
- **BREAKING**: `/mcp` requires an OAuth bearer token for every request, including `ping`. Unauthenticated requests get 401 with a pointer to nabicat's OAuth metadata, which makes Claude start its sign-in flow. The existing Claude connector must be reconnected once.
- Only nabicat admins can authorize an MCP connector.
- Publish OAuth discovery documents: protected resource metadata for `/mcp`, and authorization server metadata for nabicat's existing OAuth server.
- Extend the OAuth server from its single ChatGPT Actions client to registered clients: the existing ChatGPT Actions client (unchanged behaviour) and a Claude MCP client with its own credentials, redirect URIs, scope and consent text. The MCP client must use PKCE (S256).
- Move the proxy's safe fetching (public-address validation, pinned connections, per-hop redirect checks, size and content-type limits) into a shared module used by both the proxy and `fetch_url`; proxy behaviour is unchanged.

## Capabilities

### New Capabilities
- `mcp-authorization`: how MCP clients sign in to nabicat: discovery metadata, the authorization code flow with PKCE, who may authorize, and token checks on `/mcp`.
- `mcp-web-fetch`: the `fetch_url` tool: which URLs it accepts, what it returns, and its limits.

### Modified Capabilities
- `mcp-connector`: the "Public access" requirement is replaced by a requirement that every request carries a valid MCP access token.

## Impact

- Code: `web_app/oauth.py` (client registry, PKCE, metadata routes), `web_app/mcp/` (bearer check, `fetch_url`), a new shared fetch module extracted from `web_app/proxy/__init__.py`, `web_app/config.py`, the OAuth consent template.
- Server configuration: new environment variables for the Claude MCP client's ID, secret hash and redirect URIs in the server's `.env`.
- Operations: after deploy, remove and re-add the nabicat connector in claude.ai, entering the client ID and secret under the connector's advanced settings, then sign in as an admin.
- No new dependencies (BeautifulSoup and requests are already used).
- Out of scope: a search tool, PDFs and other non-text content, Dynamic Client Registration or client metadata documents, ChatGPT as an MCP client, non-admin access.
