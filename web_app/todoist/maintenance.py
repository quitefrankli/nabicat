"""Todoist maintenance jobs; registered in ``web_app.maintenance``."""

import logging
import re
from datetime import datetime

from pydantic import ValidationError

from web_app.encryption import client
from web_app.encryption.errors import EncryptedDataIntegrityError
from web_app.logging_utils import log_event
from web_app.maintenance import MaintenanceReport
from web_app.todoist.data_interface import DataInterface, Goal, GoalLog, Goals

# Progress used to be appended to the description as a date and text between two lines of
# ten dashes, after a blank line. Anything else, such as a block edited by hand until it
# lost a divider, is not matched and so stays in the description.
_LEGACY_LOG = re.compile(
    r"(?:\r?\n){0,2}^-{10}\r?\n"
    r"(?P<date>\d{2}/\d{2}/\d{4})\r?\n"
    r"(?P<text>(?:(?!^-{10}[ \t]*\r?$).)*?)\r?\n"
    r"-{10}[ \t]*(?=\s*\Z|\r?\n[ \t]*\r?\n)",
    re.MULTILINE | re.DOTALL,
)


def _extract_logs(description: str) -> tuple[str, list[GoalLog]]:
    """Split a description into its own text and the progress logs embedded in it."""
    logs: list[GoalLog] = []

    def take(match: re.Match[str]) -> str:
        text = match["text"].replace("\r\n", "\n").strip()
        try:
            created_at = datetime.strptime(match["date"], "%d/%m/%Y")
        except ValueError:
            return match[0]
        if not text:
            return match[0]
        logs.append(GoalLog(created_at=created_at, text=text))
        return ""

    return _LEGACY_LOG.sub(take, description), logs


def _move_logs(goal: Goal) -> int:
    goal.description, logs = _extract_logs(goal.description)
    goal.logs = sorted(logs + goal.logs, key=lambda log: log.created_at)
    return len(logs)


def extract_goal_logs(dry_run: bool) -> MaintenanceReport:
    client.require_unlocked()
    interface = DataInterface()
    report = MaintenanceReport(summary="")
    total = 0
    for path in sorted(interface.store_directory().glob("*/goals.json")):
        label = interface.store_label(path)
        try:
            if dry_run:
                goals = interface.load_model(path, Goals) or Goals()
                moved = {goal.id: _move_logs(goal) for goal in goals.goals.values()}
            else:
                with interface.edit_model(path, Goals, exclude_none=True) as goals:
                    moved = {goal.id: _move_logs(goal) for goal in goals.goals.values()}
        except (EncryptedDataIntegrityError, ValidationError) as error:
            report.failed += 1
            report.details.append(f"{label}: FAILED: {type(error).__name__}")
            log_event(
                "todoist", "todoist.log_migration_failed", level=logging.ERROR,
                store_path=label, error_type=type(error).__name__, exc_info=error,
            )
            continue
        total += sum(moved.values())
        report.details.extend(
            f"{label}: {'would move' if dry_run else 'moved'} {count} log(s) out of goal {goal_id}'s description"
            for goal_id, count in moved.items() if count
        )
    verb = "Would move" if dry_run else "Moved"
    report.summary = f"{verb} {total} progress log(s) out of goal descriptions; {report.failed} file(s) failed."
    return report
