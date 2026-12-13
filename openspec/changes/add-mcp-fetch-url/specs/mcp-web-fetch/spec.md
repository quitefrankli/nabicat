# Spec Delta

## Purpose

Lets an assistant connected to nabicat's MCP endpoint open a specific public web page and read its text, which some assistants cannot do themselves in voice chat.

## ADDED Requirements

### Requirement: Fetch URL tool listed
The MCP endpoint SHALL offer a `fetch_url` tool whose input schema requires a single string argument `url`, with a description that tells the assistant to use it to open or read a specific link or web page.

#### Scenario: Tool discovery
- **WHEN** an authorized client sends `tools/list`
- **THEN** the result contains `fetch_url` with an object input schema whose `required` list is `["url"]`

### Requirement: Readable page text
Calling `fetch_url` on a public HTML or plain-text page SHALL return a text result containing the page title (for HTML), the final URL after redirects, and the page's readable text without scripts, styles, markup or repeated whitespace.

#### Scenario: HTML page
- **WHEN** an authorized client calls `fetch_url` with an `https` URL that serves an HTML page with a title, body text and a script
- **THEN** the result is not an error and its text contains the title, the final URL and the body text, and does not contain the script's code or HTML tags

#### Scenario: Redirect followed
- **WHEN** the URL redirects to another public URL
- **THEN** the result names the final URL and contains that page's text

#### Scenario: URL without a scheme
- **WHEN** the `url` argument is `example.com/page`
- **THEN** it is fetched as `https://example.com/page`

### Requirement: Length limit
The text returned by `fetch_url` SHALL be limited to a fixed number of characters; longer pages SHALL be cut at that limit and say that the text was truncated.

#### Scenario: Long page
- **WHEN** a page's readable text is longer than the limit
- **THEN** the returned text is no longer than the limit plus a short truncation notice, and ends with that notice

### Requirement: Only public web targets
`fetch_url` SHALL fetch only `http` and `https` URLs whose hosts resolve to public addresses, at every redirect hop, and SHALL refuse loopback, private, link-local and cloud metadata targets without contacting them.

#### Scenario: Private address
- **WHEN** an authorized client calls `fetch_url` with `http://127.0.0.1/` or `http://169.254.169.254/latest/meta-data`
- **THEN** the tool result is an error saying the URL is not allowed, and no connection is made to that address

#### Scenario: Redirect to a private address
- **WHEN** a public URL redirects to a private address
- **THEN** the tool result is an error and the private address is not contacted

#### Scenario: Unsupported scheme
- **WHEN** the `url` argument is `file:///etc/passwd` or `ftp://example.com/`
- **THEN** the tool result is an error saying the URL is not allowed

### Requirement: Fetch failures reported as tool errors
When a page cannot be read, `fetch_url` SHALL return a tool result marked as an error with a short reason, not a protocol error. This covers a missing or non-string `url`, timeouts, connection failures, upstream HTTP error statuses, responses over the size limit, too many redirects, and content types other than HTML or plain text.

#### Scenario: Upstream error status
- **WHEN** the page responds with status 404
- **THEN** the tool result is an error that mentions status 404

#### Scenario: Unsupported content
- **WHEN** the URL serves `application/pdf` or an image
- **THEN** the tool result is an error saying the content type is not supported

#### Scenario: Missing argument
- **WHEN** an authorized client calls `fetch_url` without `url`
- **THEN** the tool result is an error saying a URL is required
