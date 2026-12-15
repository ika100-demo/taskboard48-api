"""Request and response models for tasks."""

import re
from datetime import date
from typing import Annotated, Any

from pydantic import BaseModel, StringConstraints, field_validator

Title = Annotated[
    str,
    StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=200),
]

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class TaskCreate(BaseModel):
    title: Title
    due_date: date | None = None

    @field_validator("due_date", mode="before")
    @classmethod
    def _strict_date(cls, value: Any) -> date | None:
        if value is None:
            return None
        if not isinstance(value, str) or not _DATE_RE.fullmatch(value):
            raise ValueError("due_date must be a date in YYYY-MM-DD format")
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("due_date must be a valid calendar date") from exc


class Task(BaseModel):
    id: str
    title: str
    due_date: date | None
