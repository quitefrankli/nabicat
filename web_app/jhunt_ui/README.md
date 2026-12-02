# JHunt panel

Behaviour is specified in `openspec/specs/jhunt-search/spec.md`. This file covers the integration with JHunt.

The panel requires a JHunt review API that exposes the additive `search` snapshot object (`criteria`, `sources`, `active_requests`, `latest_request`) and these admin-only commands:

- `POST /search/criteria` saves `{text, expected_criteria_id, expected_store_id, request_key}`.
- `POST /search/requests` atomically saves the displayed text and accepts a search using the same body.
- `GET /search/commands/{request_key}` reconciles the durable command receipt.
- `GET /search/requests/{id}` reads a known request.
- `POST /search/requests/{id}/cancel` cancels a request, given `{expected_store_id}`.

`expected_connection_generation` is sent only to NabiCat; the bridge checks it locally and never forwards it.

Connection settings come from `JHUNT_DEBUG_*` or `JHUNT_PRODUCTION_*` for the active server mode (see `ConfigManager.jhunt_connection_settings`). The same private review API connection also serves inbox, task, and application review.
