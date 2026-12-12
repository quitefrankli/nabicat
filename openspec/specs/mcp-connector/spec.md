# mcp-connector Specification

## Purpose

Lets AI assistants such as Claude connect to nabicat as a remote MCP custom connector and call the tools it offers from a conversation.

## Requirements

### Requirement: MCP endpoint over HTTP POST
nabicat SHALL serve an MCP endpoint at `/mcp` that accepts one JSON-RPC 2.0 message per HTTP POST and answers each request with a single `application/json` JSON-RPC response carrying the request's `id`. It SHALL NOT require a session ID between requests.

#### Scenario: Request answered with JSON
- **WHEN** a client POSTs a JSON-RPC request with `id` 7 to `/mcp`
- **THEN** the response has status 200, content type `application/json`, and a JSON-RPC response with `id` 7

#### Scenario: No server-sent event stream
- **WHEN** a client sends GET to `/mcp`
- **THEN** the response has status 405

### Requirement: Public access
The MCP endpoint SHALL be usable without signing in or presenting credentials, and SHALL NOT expose user data while it is public.

#### Scenario: Anonymous connector
- **WHEN** a client without a session cookie or Authorization header POSTs an `initialize` request
- **THEN** the endpoint answers it normally

### Requirement: Initialization handshake
On `initialize`, the endpoint SHALL return a protocol version, its server name and version, and declare that it offers tools. If the client's requested protocol version is supported it SHALL echo it; otherwise it SHALL return its latest supported version.

#### Scenario: Supported protocol version
- **WHEN** a client sends `initialize` requesting a protocol version the server supports
- **THEN** the result's `protocolVersion` equals the requested version, `capabilities` includes `tools`, and `serverInfo` names nabicat

#### Scenario: Unsupported protocol version
- **WHEN** a client sends `initialize` requesting an unknown protocol version
- **THEN** the result's `protocolVersion` is the server's latest supported version

### Requirement: Notifications accepted
The endpoint SHALL accept JSON-RPC notifications (messages without an `id`), including `notifications/initialized`, with status 202 and an empty body.

#### Scenario: Initialized notification
- **WHEN** a client POSTs `notifications/initialized` without an `id`
- **THEN** the response has status 202 and no body

### Requirement: Liveness ping
The endpoint SHALL answer the MCP `ping` request with an empty result.

#### Scenario: Protocol ping
- **WHEN** a client sends a `ping` request
- **THEN** the response is a JSON-RPC result that is an empty object

### Requirement: Tool discovery
On `tools/list`, the endpoint SHALL list every tool it offers with a name, a description and an input schema. The list SHALL include `ping`.

#### Scenario: Listing tools
- **WHEN** a client sends `tools/list`
- **THEN** the result's `tools` contains an entry named `ping` with a description and an object input schema that takes no required arguments

### Requirement: Ping tool
Calling the `ping` tool SHALL return a short text result saying nabicat is up and stating the current server time in Sydney, so it can be read aloud in voice chat.

#### Scenario: Calling ping
- **WHEN** a client sends `tools/call` with name `ping` and no arguments
- **THEN** the result is not an error and its text content contains "pong" and the current Sydney time

### Requirement: Protocol errors
The endpoint SHALL answer malformed or unsupported messages with JSON-RPC errors: parse error (-32700) for invalid JSON, invalid request (-32600) for non-request bodies including batches, method not found (-32601) for unknown methods, and invalid params (-32602) for unknown tool names.

#### Scenario: Invalid JSON
- **WHEN** a client POSTs a body that is not valid JSON
- **THEN** the response has status 400 and a JSON-RPC error with code -32700

#### Scenario: Batch request
- **WHEN** a client POSTs a JSON array of requests
- **THEN** the response has status 400 and a JSON-RPC error with code -32600

#### Scenario: Unknown method
- **WHEN** a client sends a request with method `resources/list`
- **THEN** the response is a JSON-RPC error with code -32601 and the request's `id`

#### Scenario: Unknown tool
- **WHEN** a client sends `tools/call` with name `does_not_exist`
- **THEN** the response is a JSON-RPC error with code -32602 and the request's `id`
