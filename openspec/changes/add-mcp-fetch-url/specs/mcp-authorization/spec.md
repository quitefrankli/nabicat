# Spec Delta

## Purpose

Controls who can use nabicat's MCP endpoint: how MCP clients such as Claude discover nabicat's OAuth server, sign a nabicat admin in, and present tokens on every MCP request.

## ADDED Requirements

### Requirement: Protected resource metadata
nabicat SHALL publish OAuth protected resource metadata for the MCP endpoint at `/.well-known/oauth-protected-resource/mcp` and `/.well-known/oauth-protected-resource`, naming the MCP endpoint URL as the resource, nabicat as its authorization server, and the MCP scope.

#### Scenario: Client discovers the authorization server
- **WHEN** a client GETs `/.well-known/oauth-protected-resource/mcp`
- **THEN** the JSON response has `resource` equal to the site's `/mcp` URL, `authorization_servers` containing the site's origin, and `scopes_supported` containing the MCP scope

### Requirement: Authorization server metadata
nabicat SHALL publish OAuth authorization server metadata at `/.well-known/oauth-authorization-server`, giving its issuer, authorization, token and revocation endpoints, the `code` response type, the `authorization_code` and `refresh_token` grants, `S256` PKCE, and client secret authentication.

#### Scenario: Client reads server metadata
- **WHEN** a client GETs `/.well-known/oauth-authorization-server`
- **THEN** the JSON response has `issuer` equal to the site's origin, `authorization_endpoint` and `token_endpoint` under `/oauth/`, and `code_challenge_methods_supported` equal to `["S256"]`

### Requirement: Unauthenticated MCP requests are challenged
A request to `/mcp` without a valid MCP access token SHALL be refused with status 401 and a `WWW-Authenticate: Bearer` header whose `resource_metadata` parameter gives the protected resource metadata URL.

#### Scenario: No token
- **WHEN** a client POSTs `initialize` to `/mcp` without an Authorization header
- **THEN** the response has status 401 and a `WWW-Authenticate` header naming `resource_metadata` with the `/.well-known/oauth-protected-resource/mcp` URL

#### Scenario: Unknown or expired token
- **WHEN** a client POSTs to `/mcp` with a bearer token nabicat did not issue or that has expired
- **THEN** the response has status 401 with the same challenge

#### Scenario: Token for another purpose
- **WHEN** a client POSTs to `/mcp` with a valid ChatGPT Actions access token
- **THEN** the response has status 403 and the request is not processed

### Requirement: Registered MCP client
nabicat SHALL issue MCP tokens only to the pre-registered MCP client, identified by its client ID and authenticated by its client secret at the token endpoint, and SHALL redirect only to that client's registered redirect URIs, which by default are Claude's connector callbacks.

#### Scenario: Unregistered redirect URI
- **WHEN** an authorization request uses the MCP client ID with a redirect URI that is not registered for it
- **THEN** nabicat responds with status 400 and does not redirect

#### Scenario: Wrong client secret
- **WHEN** the token endpoint receives the MCP client ID with an incorrect secret
- **THEN** it responds with status 401 and `invalid_client`

### Requirement: PKCE required for MCP clients
An MCP authorization request SHALL include an `S256` code challenge, and the token exchange SHALL succeed only with the matching code verifier.

#### Scenario: Missing code challenge
- **WHEN** an MCP authorization request has no `code_challenge`, or a method other than `S256`
- **THEN** nabicat responds with status 400 and does not issue a code

#### Scenario: Wrong code verifier
- **WHEN** the token endpoint receives a valid MCP authorization code with a code verifier that does not match its challenge
- **THEN** it responds with status 400 and `invalid_grant`, and the code cannot be used again

### Requirement: Resource indicator
When an MCP authorization or token request includes a `resource` parameter, it SHALL equal the MCP endpoint URL; otherwise the request is refused with `invalid_target`.

#### Scenario: Foreign resource
- **WHEN** an MCP authorization request names `resource=https://example.com/mcp`
- **THEN** nabicat refuses it with `invalid_target`

### Requirement: Only admins authorize MCP clients
Signing in through the MCP authorization flow SHALL require a nabicat admin, who approves access on a consent page that says the client will be able to use nabicat's MCP tools, including fetching web pages through nabicat. Non-admins SHALL be refused, and MCP tokens SHALL stop working if their user is no longer an admin.

#### Scenario: Admin approves
- **WHEN** a signed-in admin approves the MCP consent page
- **THEN** nabicat redirects to the client's redirect URI with an authorization code and the original `state`

#### Scenario: Non-admin
- **WHEN** a signed-in user who is not an admin opens an MCP authorization request
- **THEN** nabicat redirects to the client with `error=access_denied` and issues no code

#### Scenario: Admin rights removed
- **WHEN** a client presents an MCP access token whose user is no longer an admin
- **THEN** `/mcp` responds with status 403

### Requirement: MCP token lifecycle
A successful MCP code exchange SHALL return a bearer access token, its lifetime and a refresh token. Refreshing SHALL rotate the refresh token, and revoking a token SHALL make it unusable on `/mcp`.

#### Scenario: Full sign-in and use
- **WHEN** an MCP client completes authorization with PKCE, exchanges the code, and calls `/mcp` with the access token
- **THEN** the MCP request is processed normally

#### Scenario: Refresh rotates
- **WHEN** the MCP client exchanges its refresh token
- **THEN** it receives a new access and refresh token, and the old refresh token is rejected on reuse

### Requirement: ChatGPT Actions sign-in unchanged
The existing ChatGPT Actions client SHALL keep its current authorization flow, scope and consent text, and its tokens SHALL keep working for the Actions API.

#### Scenario: ChatGPT Actions flow
- **WHEN** the ChatGPT Actions client completes its authorization code flow without PKCE
- **THEN** it receives tokens that work for the Actions API and not for `/mcp`
