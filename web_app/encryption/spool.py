"""Temporary storage for uploads that never holds their plaintext on disk."""

from __future__ import annotations

import io
import os
import tempfile

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from web_app.config import ConfigManager

_BLOCK_BYTES = algorithms.AES.block_size // 8


class EncryptedSpool(io.RawIOBase):
    """A seekable temporary file whose larger contents reach disk only encrypted.

    The key is random and lives only in this object, so whatever is left on disk
    is unreadable once it is closed or the process dies. It uses AES-CTR so that
    any size can be written in little memory and read from any position. Data can
    only be appended: rewriting a position would reuse its keystream.
    """

    def __init__(self) -> None:
        super().__init__()
        self._file = tempfile.SpooledTemporaryFile(max_size=ConfigManager().encryption.spool_memory_max_bytes)
        self._key = os.urandom(ConfigManager().encryption.key_bytes)
        self._first_counter = int.from_bytes(os.urandom(_BLOCK_BYTES))
        self._encryptor = self._cipher(0).encryptor()
        self._size = 0
        self._position = 0

    def readable(self) -> bool:
        return True

    def writable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def write(self, data) -> int:
        if self._position != self._size:
            raise io.UnsupportedOperation("an encrypted spool can only be appended to")
        self._file.seek(self._size)
        self._file.write(self._encryptor.update(data))
        written = memoryview(data).nbytes
        self._size += written
        self._position = self._size
        return written

    def readinto(self, buffer) -> int:
        self._file.seek(self._position)
        data = self._file.read(len(buffer))
        block, offset = divmod(self._position, _BLOCK_BYTES)
        decryptor = self._cipher(block).decryptor()
        decryptor.update(bytes(offset))  # skip to the position within the block
        buffer[:len(data)] = decryptor.update(data)
        self._position += len(data)
        return len(data)

    def readall(self) -> bytes:
        return self.read(max(self._size - self._position, 0))

    def seek(self, offset: int, whence: int = os.SEEK_SET) -> int:
        start = {os.SEEK_SET: 0, os.SEEK_CUR: self._position, os.SEEK_END: self._size}[whence]
        if start + offset < 0:
            raise ValueError("negative seek position")
        self._position = start + offset
        return self._position

    def tell(self) -> int:
        return self._position

    def close(self) -> None:
        self._file.close()
        super().close()

    def _cipher(self, block: int) -> Cipher:
        counter = (self._first_counter + block) % (1 << (8 * _BLOCK_BYTES))
        return Cipher(algorithms.AES(self._key), modes.CTR(counter.to_bytes(_BLOCK_BYTES)))
