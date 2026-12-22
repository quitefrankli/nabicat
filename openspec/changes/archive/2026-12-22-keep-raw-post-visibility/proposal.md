# Proposal

## Why

Uploading a new version of a raw post without a visibility made it public, even if it was restricted or unlisted. `api_helper upload-post` never sends a visibility, so updating a restricted post exposed it.

## What Changes

- Replacing a raw post without giving a visibility keeps its current one. New posts are still public by default.

## Capabilities

### Modified Capabilities

- `loft-posts`: adds the rules for replacing a raw post.

## Impact

- `web_app/loft/__init__.py` (`upload_post`) and its tests.
