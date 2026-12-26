import logging
import shutil

from contextlib import contextmanager
from pathlib import Path
from datetime import datetime
from typing import * # type: ignore
from enum import Enum
from uuid import uuid4
from pydantic import BaseModel, Field

from web_app.encryption import client as encryption_client
from web_app.encryption.cipher import is_sealed
from web_app.encryption.errors import EncryptedDataIntegrityError
from web_app.logging_utils import log_event
from web_app.users import User
from web_app.data_interface import DataClass, DataInterface as BaseDataInterface
from web_app.config import ConfigManager


class GoalState(Enum):
    ACTIVE = 0
    COMPLETED = 1
    FAILED = 2
    BACKLOGGED = 3


class GoalLog(BaseModel):
    id: str = Field(default_factory=lambda: uuid4().hex)
    created_at: datetime = Field(default_factory=lambda: datetime.now())
    text: str
    images: List[str] = []  # image IDs, oldest first


class Goal(BaseModel):
    id: int
    name: str
    state: GoalState
    description: str = ""
    creation_date: datetime = Field(default_factory=lambda: datetime.now())
    completion_date: Optional[datetime] = None
    planned_completion_date: Optional[datetime] = None
    last_modified: datetime = Field(default_factory=lambda: datetime.now())
    parent: Optional[int] = None
    children: List[int] = []
    logs: List[GoalLog] = []  # oldest first
    images: List[str] = []  # image IDs, oldest first

    def add_log(self, text: str, images: Sequence[str] = ()) -> GoalLog:
        log = GoalLog(text=text, images=list(images))
        self.logs.append(log)
        self.last_modified = log.created_at
        return log

    @property
    def closed_at(self) -> datetime:
        """When a completed or failed goal was closed; only completion has its own date."""
        return self.completion_date or self.last_modified


class Goals(BaseModel):
    goals: Dict[int, Goal] = {}

    def image_ids(self) -> Set[str]:
        return {
            image
            for goal in self.goals.values()
            for owner in (goal, *goal.logs)
            for image in owner.images
        }


class DataInterface(BaseDataInterface):
    data_class = DataClass.ENCRYPTED

    def __init__(self) -> None:
        super().__init__()
        self.todoist_data_directory = ConfigManager().save_data_path / "todoist"

    def load_goals(self, user: User) -> Goals:
        """Read-only load. For mutations use edit_goals() so the write is locked."""
        return self.load_model(self._get_goals_file(user), Goals) or Goals(goals={})

    @contextmanager
    def edit_goals(self, user: User) -> Iterator[Goals]:
        """Transactional edit: `with di.edit_goals(user) as goals: goals...`.

        Locks the user's goals.json, loads it fresh, and saves on clean exit
        (only if changed). Callers perform just the in-memory mutation: images
        that no goal or log references afterwards have their files deleted.
        """
        with self.edit_model(self._get_goals_file(user), Goals, exclude_none=True) as goals:
            before = goals.image_ids()
            yield goals
            removed = before - goals.image_ids()
        self._delete_images(user, removed)

    @contextmanager
    def new_images(self, user: User, images: Sequence[bytes]) -> Iterator[List[str]]:
        """Store images for the goal edit made in the block, yielding their IDs.

        They are deleted again if the block, and so the edit, fails.
        """
        stored = []
        try:
            for image in images:
                image_id = str(uuid4())
                path = self._image_path(user, image_id)
                self.atomic_write(path, encryption_client.encrypt(self.store_label(path), image))
                stored.append(image_id)
            yield stored
        except BaseException:
            self._delete_images(user, stored)
            raise

    def read_image(self, user: User, image_id: str) -> Optional[bytes]:
        path = self._image_path(user, image_id)
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            encryption_client.require_unlocked()
            return None
        if not is_sealed(data):
            encryption_client.require_unlocked()
            raise EncryptedDataIntegrityError(self.store_label(path))
        return encryption_client.decrypt(self.store_label(path), data)

    def images_size(self, user: User) -> int:
        return sum(info.st_size for info in self._data_files((self._images_directory(user),)).values())

    def _delete_images(self, user: User, image_ids: Iterable[str]) -> None:
        for image_id in image_ids:
            try:
                self.atomic_delete(self._image_path(user, image_id))
            except OSError as error:
                # The goals are already saved; a leftover file is sealed and unreferenced.
                log_event(
                    "todoist", "todoist.image_delete_failed", level=logging.WARNING,
                    image_id=image_id, exc_info=error, error_type=type(error).__name__,
                )

    def store_directory(self) -> Path:
        return self.todoist_data_directory

    def backup_data(self, backup_dir: Path) -> None:
        self._backup_subtree(self.todoist_data_directory, backup_dir, "todoist")

    def delete_user_data(self, user: User) -> None:
        shutil.rmtree(self.todoist_data_directory / user.folder, ignore_errors=True)

    def _get_goals_file(self, user: User) -> Path:
        return self.todoist_data_directory / user.folder / "goals.json"

    def _images_directory(self, user: User) -> Path:
        return self.todoist_data_directory / user.folder / "images"

    def _image_path(self, user: User, image_id: str) -> Path:
        return self._images_directory(user) / f"{image_id}.webp"
