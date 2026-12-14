from __future__ import annotations

import json
import os
import random
import shutil
import string
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import BinaryIO, ClassVar, TextIO, TypeVar

from git import Repo
from pydantic import BaseModel

from web_app.config import ConfigManager
from web_app.encryption import client as encryption_client
from web_app.encryption.cipher import is_sealed
from web_app.encryption.errors import EncryptedDataIntegrityError
from web_app.users import User, UsersFile

Model = TypeVar("Model", bound=BaseModel)


class DataClass(StrEnum):
    """Whether a store's models are encrypted at rest (see the data-encryption spec)."""

    ENCRYPTED = "encrypted"
    UNENCRYPTED = "unencrypted"


class DataInterface:
    data_class: ClassVar[DataClass] = DataClass.UNENCRYPTED

    def __init__(self) -> None:
        from web_app.redis_client import rmw_lock

        config = ConfigManager()
        self.data_root = config.save_data_path.parent
        self._lock_factory = rmw_lock
        self.backups_directory = config.save_data_path.parent / "backups"
        self.users_file = config.save_data_path / "users.json"
        self.metadata_filename = "metadata.json"

    def app_path(self, *parts: str | Path) -> Path:
        return self._safe_path(self.data_root, parts)

    def user_path(self, user: User, *parts: str | Path) -> Path:
        if not user.folder or "/" in user.folder or "\\" in user.folder or user.folder in {".", ".."}:
            raise ValueError("user folder must be a safe path component")
        return self._safe_path(self.data_root / user.folder, parts)

    def load_model(self, path: Path, model: type[Model]) -> Model | None:
        self._assert_path(path)
        if not path.exists():
            if self.data_class is DataClass.ENCRYPTED:
                # Locked behaviour must not depend on whether the user has data yet.
                encryption_client.require_unlocked()
            return None
        data = path.read_bytes()
        if self.data_class is DataClass.ENCRYPTED:
            label = self.store_label(path)
            if not is_sealed(data):
                # Before migration, plaintext files must read as locked, not tampered.
                encryption_client.require_unlocked()
                raise EncryptedDataIntegrityError(label)
            data = encryption_client.decrypt(label, data)
        return model.model_validate_json(data)

    @contextmanager
    def edit_model(self, path: Path, model: type[Model], *, exclude_none: bool = False) -> Iterator[Model]:
        self._assert_path(path)
        with self._model_lock(path):
            current = self.load_model(path, model) or model()
            before = current.model_dump_json(exclude_none=exclude_none)
            yield current
            if current.model_dump_json(exclude_none=exclude_none) != before:
                self._save_model(path, current, exclude_none=exclude_none)

    def store_directory(self) -> Path:
        """The directory holding this store's models; required for encrypted stores."""
        raise NotImplementedError("Method not overriden")

    def plaintext_files(self) -> Iterator[Path]:
        """This encrypted store's files still in plaintext, for the migration job.

        Hidden files and folders (such as a stray `.claude/`) are not store data.
        """
        root = self.store_directory()
        for path in sorted(root.rglob("*.json")):
            if not any(part.startswith(".") for part in path.relative_to(root).parts) \
                    and not is_sealed(path.read_bytes()):
                yield path

    def encrypt_plaintext_file(self, path: Path) -> bool:
        """Seal one plaintext JSON file of this encrypted store; False if already sealed."""
        self._assert_path(path)
        with self._model_lock(path):
            data = path.read_bytes()
            if is_sealed(data):
                return False
            json.loads(data)  # never seal something that is not a model file
            self.atomic_write(path, encryption_client.encrypt(self.store_label(path), data))
        return True

    def _model_lock(self, path: Path):
        return self._lock_factory(f"model:{path.relative_to(self.data_root)}")

    def ensure_private_directory(self, path: Path) -> None:
        """Create missing private parents without touching ancestors outside app data."""
        self._assert_path(path)
        if not path.exists():
            if path != self.data_root:
                self.ensure_private_directory(path.parent)
            path.mkdir(mode=ConfigManager().app_data_dir_mode, exist_ok=True)

    def _copy_private_file(self, source: str | Path, destination: str | Path) -> str:
        path = Path(destination)
        with Path(source).open("rb") as stream:
            self.atomic_write(path, stream=stream)
        return str(path)

    def atomic_write(
        self,
        path: Path,
        data: str | bytes | None = None,
        *,
        stream: BinaryIO | TextIO | None = None,
        encoding: str = "utf-8",
    ) -> None:
        if data is None and stream is None:
            raise ValueError("either data or stream must be provided")
        if data is not None and stream is not None:
            raise ValueError("data and stream are mutually exclusive")
        self._assert_path(path)
        self.ensure_private_directory(path.parent)
        temporary_path: Path | None = None
        try:
            config = ConfigManager()
            with tempfile.NamedTemporaryFile("wb", dir=path.parent, delete=False) as temporary:
                temporary_path = Path(temporary.name)
                if data is not None:
                    temporary.write(data if isinstance(data, bytes) else data.encode(encoding))
                else:
                    assert stream is not None
                    while chunk := stream.read(config.atomic_write_chunk_size):
                        temporary.write(chunk if isinstance(chunk, bytes) else chunk.encode(encoding))
                temporary.flush()
                os.fsync(temporary.fileno())
            temporary_path.chmod(config.atomic_write_file_mode)
            os.replace(temporary_path, path)
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

    def atomic_delete(self, path: Path) -> bool:
        self._assert_path(path)
        try:
            path.unlink()
        except FileNotFoundError:
            return False
        return True

    def _save_model(
        self,
        path: Path,
        model: BaseModel,
        *,
        exclude_none: bool = False,
        store_path: Path | None = None,
    ) -> None:
        """Write the model to path; encrypted stores seal it as store_path (default: path).

        A backup copy passes its live store_path, so it restores in place.
        """
        data = model.model_dump_json(indent=4, exclude_none=exclude_none).encode()
        if self.data_class is DataClass.ENCRYPTED:
            data = encryption_client.encrypt(self.store_label(store_path or path), data)
        self.atomic_write(path, data)

    @staticmethod
    def store_label(path: Path) -> str:
        """The path's identity for encryption, stable across data roots and backups."""
        return path.relative_to(ConfigManager().save_data_path).as_posix()

    def _assert_path(self, path: Path) -> None:
        try:
            path.resolve(strict=False).relative_to(self.data_root.resolve())
        except ValueError as error:
            raise ValueError("path must remain inside app data") from error

    @staticmethod
    def _safe_path(root: Path, parts: tuple[str | Path, ...]) -> Path:
        relative = Path(*parts)
        if relative.is_absolute() or any(part in {".", ".."} for part in relative.parts):
            raise ValueError("path must remain inside app data")
        return root / relative
    
    def delete_user_data(self, user: User) -> None:
        raise NotImplementedError("Method not overriden")
    
    def backup_data(self, backup_dir: Path) -> None:
        if type(self) != DataInterface:
            raise NotImplementedError("Meothd not overriden")
        self.generate_metadata_file(backup_dir)
        self._copy_private_file(self.users_file, backup_dir / "users.json")
        # Already wrapped by the passphrase; a backup needs it to be restorable.
        keyring = ConfigManager().encryption.keyring_path
        if keyring.exists():
            self._copy_private_file(keyring, backup_dir / keyring.name)

    def _backup_subtree(self, src_dir: Path, backup_dir: Path, name: str, *, ignore=None) -> None:
        """Copy a subapp's data subtree into the backup, no-op if it doesn't exist.

        Uses ``dirs_exist_ok=True`` so a re-run into an existing backup dir
        merges rather than raising.
        """
        if src_dir.exists():
            destination = backup_dir / name
            self.ensure_private_directory(destination)
            try:
                shutil.copytree(
                    src_dir, destination, dirs_exist_ok=True,
                    copy_function=self._copy_private_file, ignore=ignore,
                )
            finally:
                # copytree copies source directory modes even with a custom copier.
                for root, directories, _ in os.walk(destination, followlinks=False):
                    Path(root).chmod(ConfigManager().app_data_dir_mode)
                    for directory in directories:
                        path = Path(root) / directory
                        if not path.is_symlink():
                            path.chmod(ConfigManager().app_data_dir_mode)

    def load_users(self) -> dict[str, User]:
        """Read-only load. For mutations use edit_users() so the write is locked."""
        users_file = self.load_model(self.users_file, UsersFile) or UsersFile()
        return users_file.as_dict()

    def edit_users(self):
        """Transactional edit of users.json.

        `with di.edit_users() as users: users.add(...)` — locks the file, loads
        fresh, saves on clean exit (only if changed). `users` is a UsersFile
        with dict-style helpers (get/contains/add/remove).
        """
        return self.edit_model(self.users_file, UsersFile)

    @staticmethod
    def generate_random_string(length: int | None = None) -> str:
        if length is None:
            length = ConfigManager().random_string_length
        letters = string.ascii_lowercase
        result_str = ''.join(random.choice(letters) for _ in range(length))

        return result_str

    def generate_new_user(self, username: str, password: str) -> User:
        users = self.load_users()
        used_folders = {user.folder for user in users.values()}
        for _ in range(ConfigManager().random_generation_attempts):
            folder = self.generate_random_string()
            if folder not in used_folders:
                return User.create(username, password, folder)
        raise RuntimeError("Could not generate unique folder")
    
    def generate_metadata_file(self, backup_dir: Path) -> None:
        repo = Repo(".")
        commit_hash = repo.head.commit.hexsha
        data = {
            "commit_hash": commit_hash,
        }
        self.atomic_write(backup_dir / self.metadata_filename,
                          data=json.dumps(data, indent=4),
                          encoding='utf-8')

    def generate_backup_dir(self) -> Path:
        timestamp = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
        new_backup = self.backups_directory / timestamp
        self.ensure_private_directory(new_backup)
        self._prune_backups()
        return new_backup

    def _prune_backups(self) -> None:
        max_count = ConfigManager().backup_max_count
        backups = sorted(p for p in self.backups_directory.iterdir() if p.is_dir())
        for old in backups[:-max_count]:
            shutil.rmtree(old)

    def find_avail_temp_file_path(self, ext: str = "") -> Path:
        dir = ConfigManager().temp_dir
        ext = ext if ext.startswith('.') else f".{ext}"
        config = ConfigManager()
        for _ in range(config.random_generation_attempts):
            temp_file = dir / f"{self.generate_random_string(config.random_string_length)}{ext}"
            if not temp_file.exists():
                return temp_file
        raise RuntimeError("Could not find available temporary file path")
