import shutil

from pathlib import Path
from datetime import datetime
from typing import * # type: ignore
from enum import Enum
from uuid import uuid4
from pydantic import BaseModel, Field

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

    def add_log(self, text: str) -> GoalLog:
        log = GoalLog(text=text)
        self.logs.append(log)
        self.last_modified = log.created_at
        return log

    @property
    def closed_at(self) -> datetime:
        """When a completed or failed goal was closed; only completion has its own date."""
        return self.completion_date or self.last_modified


class Goals(BaseModel):
    goals: Dict[int, Goal] = {}


class DataInterface(BaseDataInterface):
    data_class = DataClass.ENCRYPTED

    def __init__(self) -> None:
        super().__init__()
        self.todoist_data_directory = ConfigManager().save_data_path / "todoist"

    def load_goals(self, user: User) -> Goals:
        """Read-only load. For mutations use edit_goals() so the write is locked."""
        return self.load_model(self._get_goals_file(user), Goals) or Goals(goals={})

    def edit_goals(self, user: User):
        """Transactional edit: `with di.edit_goals(user) as goals: goals...`.

        Locks the user's goals.json, loads it fresh, and saves on clean exit
        (only if changed). Callers perform just the in-memory mutation.
        """
        return self.edit_model(self._get_goals_file(user), Goals, exclude_none=True)

    def store_directory(self) -> Path:
        return self.todoist_data_directory

    def backup_data(self, backup_dir: Path) -> None:
        self._backup_subtree(self.todoist_data_directory, backup_dir, "todoist")

    def delete_user_data(self, user: User) -> None:
        shutil.rmtree(self.todoist_data_directory / user.folder, ignore_errors=True)

    def _get_goals_file(self, user: User) -> Path:
        return self.todoist_data_directory / user.folder / "goals.json"
