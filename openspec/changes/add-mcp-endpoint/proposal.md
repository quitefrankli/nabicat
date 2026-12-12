# Proposal

## Why

nabicat has no way for an AI assistant to act on it from a conversation. Claude (and ChatGPT) can call remote Model Context Protocol (MCP) servers added as custom connectors, including, at times, from voice chat. A minimal, authless MCP endpoint with a single `ping` tool proves the end-to-end path (connector setup, typed chat, voice) before investing in authentication and real tools.

## What Changes

- Add a public MCP endpoint at `/mcp` that speaks the MCP Streamable HTTP transport in its stateless, JSON-response form.
- Support the MCP lifecycle and discovery needed by Claude's custom connectors: `initialize`, the `notifications/initialized` notification, `ping`, `tools/list` and `tools/call`.
- Expose one tool, `ping`, which confirms nabicat is up and reports the current server time in Sydney.
- No authentication in this phase: the endpoint exposes no user data. OAuth for connectors is deferred to the change that adds the first data-touching tool.

## Capabilities

### New Capabilities
- `mcp-connector`: the remote MCP endpoint that AI assistants connect to as a custom connector, its protocol behaviour, and the tools it offers.

### Modified Capabilities

None.

## Impact

- New Flask blueprint (`web_app/mcp/`), registered in `blueprint_registration.py`, CSRF-exempt.
- New `ConfigManager` constants (URL prefix, server name/version, supported protocol versions, ping timezone).
- No new dependencies, no data files, no Redis state.
- Operational: after deploy, add `https://<nabicat domain>/mcp` as a custom connector in claude.ai (Settings → Connectors) to test from typed chat and voice.
- Out of scope: OAuth/connector authentication, ChatGPT-specific setup, any tool that reads or writes user data, server-sent event streams.
