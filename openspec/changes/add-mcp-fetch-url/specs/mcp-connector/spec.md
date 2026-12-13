# Spec Delta

## ADDED Requirements

### Requirement: Authorized access
Every request to the MCP endpoint SHALL carry a valid MCP access token for a nabicat admin, as specified by `mcp-authorization`; the endpoint SHALL process no MCP message, including `initialize` and `ping`, without one.

#### Scenario: Authorized connector
- **WHEN** a client POSTs an `initialize` request to `/mcp` with a valid MCP access token for an admin
- **THEN** the endpoint answers it normally

#### Scenario: Anonymous connector
- **WHEN** a client without an Authorization header POSTs an `initialize` request
- **THEN** the endpoint responds with status 401 and does not answer the request

## REMOVED Requirements

### Requirement: Public access
**Reason**: The endpoint now offers `fetch_url`, which must not be usable by the public, and MCP clients sign in per connection rather than per tool, so the whole endpoint requires authorization.
**Migration**: Remove and re-add the nabicat connector in claude.ai, enter the MCP client ID and secret in its advanced settings, and sign in as a nabicat admin.
