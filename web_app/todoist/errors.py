from typing import Any

from web_app.errors import APIError


class TodoistRejection(APIError):
    """A form submission refused without changing anything; the page shows its message."""

    def __init__(self, message: str, *, event: str, reason: str, status: int = 400, **log_fields: Any):
        super().__init__(message, reason=reason)
        self.event = event
        self.status = status
        self.log_fields = log_fields
