import io
import os
import zipfile

import pytest

from web_app.config import ConfigManager
from web_app.encryption.spool import EncryptedSpool


def test_larger_uploads_reach_disk_only_encrypted_and_read_back_exactly(monkeypatch):
    monkeypatch.setattr(ConfigManager().encryption, "spool_memory_max_bytes", 1000)
    content = b"a very recognisable secret " * 1000
    spool = EncryptedSpool()
    for start in range(0, len(content), 777):
        spool.write(content[start:start + 777])

    disk = spool._file
    assert disk._rolled
    disk.seek(0)
    stored = disk.read()
    assert len(stored) == len(content) and b"recognisable" not in stored

    for position, size in ((0, 10), (15, 2), (16, 16), (5000, 9999), (len(content) - 3, 50)):
        spool.seek(position)
        assert spool.read(size) == content[position:position + size]
    spool.seek(100)
    assert spool.read() == content[100:] and spool.read() == b""
    assert spool.seek(-5, os.SEEK_END) == len(content) - 5

    spool.seek(0)
    with pytest.raises(io.UnsupportedOperation):  # would reuse the keystream
        spool.write(b"x")


def test_folder_archives_can_be_read_from_a_spool():
    spool = EncryptedSpool()
    with zipfile.ZipFile(archive := io.BytesIO(), "w", zipfile.ZIP_DEFLATED) as target:
        target.writestr("notes/a.txt", "hello " * 5000)
    spool.write(archive.getvalue())
    spool.seek(0)
    with zipfile.ZipFile(spool) as source:
        assert source.read("notes/a.txt") == b"hello " * 5000


@pytest.mark.parametrize("path", ["/file_store/upload", "/todoist/goal/log", "/loft/new"])
def test_every_multipart_upload_is_spooled_encrypted(app, path):
    from flask import request

    data = {"file": (io.BytesIO(b"x" * 1024 * 1024), "a.bin")}
    with app.test_request_context(path, method="POST", data=data):
        upload = request.files["file"]
        assert isinstance(upload.stream, EncryptedSpool)
        assert upload.read() == b"x" * 1024 * 1024
