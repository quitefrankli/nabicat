# File Store

Authenticated file and folder management under `/file_store`, including uploads, downloads, thumbnails, moves, and bulk deletion.

- Metadata writes use `DataInterface.edit_metadata`.
- `metadata.json` is an encrypted store, and small blobs and all thumbnails are sealed (see the data-encryption spec). Read blob contents only through `DataInterface.open_blob`, which decrypts according to `FileMetadata.encrypted`, and take sizes from metadata rather than the file on disk. Every route except static files requires the server to be unlocked. File names and paths are encrypted data: never log them (request events for this app log only the route template), and keep them out of exception messages that get logged.
- Markdown previews are rendered on the server by `markdown.py` as an HTML fragment. Raw HTML in the file must stay escaped: `preview.js` inserts the fragment into the page without sanitizing it.
- The image grid's lazy loader lives in `static/script.js`.
- nginx streams `/file_store/upload` and `/api/push` bodies to Flask instead of storing them, so an upload occupies a server thread while it arrives. Flask spools every multipart file through `EncryptedSpool` (`web_app/encryption/spool.py`); never copy an upload to a plain temp file.
