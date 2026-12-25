"""User models persisted by NabiCat's account system."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, RootModel, model_validator
from werkzeug.security import check_password_hash, generate_password_hash

from web_app.config import ConfigManager

# app_user_folder_pattern does not allow this in a folder name.
_SESSION_VERSION_SEPARATOR = ":"


class User(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    id: str = Field(default="", alias="username")
    password: str = ""
    folder: str = ""
    is_admin: bool = False
    is_elevated: bool = False
    # Raised to end every existing browser session (see get_id).
    session_version: int = 0

    def __init__(
        self,
        username: str = "",
        password: str = "",
        folder: str = "",
        is_admin: bool = False,
        is_elevated: bool = False,
        **data: Any,
    ) -> None:
        if "id" in data and not username:
            username = str(data.pop("id"))
        super().__init__(
            username=username,
            password=password,
            folder=folder,
            is_admin=is_admin,
            is_elevated=is_elevated,
            **data,
        )

    @classmethod
    def create(
        cls,
        username: str,
        password: str,
        folder: str,
        is_admin: bool = False,
        is_elevated: bool = False,
    ) -> User:
        user = cls(username, folder=folder, is_admin=is_admin, is_elevated=is_elevated)
        user.set_password(password)
        return user

    def get_id(self) -> str:
        """Identify login sessions by the account's unique folder, not its username:
        a username can be registered again after its account is deleted. Raising
        session_version changes the identity, which ends every existing session."""
        if not self.session_version:
            return self.folder
        return f"{self.folder}{_SESSION_VERSION_SEPARATOR}{self.session_version}"

    @property
    def is_authenticated(self) -> bool:
        return True

    @property
    def is_active(self) -> bool:
        return True

    @property
    def is_anonymous(self) -> bool:
        return False

    def set_password(self, password: str) -> None:
        config = ConfigManager()
        self.password = (
            f"{config.password_hash_prefix}"
            f"{generate_password_hash(password, method=config.password_hash_method)}"
        )

    def change_password(self, password: str) -> None:
        """Set a new password and end every existing browser session."""
        self.set_password(password)
        self.session_version += 1

    def verify_password(self, password: str) -> bool:
        prefix = ConfigManager().password_hash_prefix
        if not self.password.startswith(prefix):
            return False
        try:
            return check_password_hash(self.password.removeprefix(prefix), password)
        except ValueError:
            return False

    def has_elevated_access(self) -> bool:
        return self.is_admin or self.is_elevated


class UsersFile(RootModel[list[User]]):
    root: list[User] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_identity_keys(self) -> UsersFile:
        usernames = [user.id for user in self.root]
        folders = [user.folder for user in self.root]
        if any(not username for username in usernames) or len(usernames) != len(set(usernames)):
            raise ValueError("usernames must be non-empty and unique")
        if any(
            not re.fullmatch(ConfigManager().app_user_folder_pattern, folder)
            for folder in folders
        ):
            raise ValueError("user folders must be safe opaque names")
        if len(folders) != len(set(folders)):
            raise ValueError("user folders must be unique")
        return self

    def as_dict(self) -> dict[str, User]:
        return {user.id: user for user in self.root}

    def get(self, username: str) -> User | None:
        return self.as_dict().get(username)

    def __contains__(self, username: str) -> bool:
        return username in self.as_dict()

    def add(self, user: User) -> None:
        self.root = type(self)(root=[*self.root, user]).root

    def remove(self, username: str) -> None:
        self.root = [user for user in self.root if user.id != username]
