from datetime import date
from typing import Any

import pytest
from pydantic import ValidationError

from taskboard48_api.tasks.models import TaskCreate


def test_title_is_trimmed() -> None:
    assert TaskCreate(title="  Call Bob  ").title == "Call Bob"


def test_title_length_boundary() -> None:
    assert len(TaskCreate(title="a" * 200).title) == 200
    assert len(TaskCreate(title="  " + "a" * 200 + "  ").title) == 200
    with pytest.raises(ValidationError):
        TaskCreate(title="a" * 201)


@pytest.mark.parametrize("title", ["", "   ", "\t\n", 5, None, ["a"]])
def test_bad_titles(title: Any) -> None:
    with pytest.raises(ValidationError) as exc:
        TaskCreate(title=title)
    assert exc.value.errors()[0]["loc"] == ("title",)


def test_missing_title() -> None:
    with pytest.raises(ValidationError):
        TaskCreate.model_validate({})


def test_valid_and_missing_due_date() -> None:
    parsed = TaskCreate.model_validate({"title": "x", "due_date": "2027-01-31"})
    assert parsed.due_date == date(2027, 1, 31)
    assert TaskCreate(title="x", due_date=None).due_date is None
    assert TaskCreate(title="x").due_date is None
    past = TaskCreate.model_validate({"title": "x", "due_date": "2000-01-01"})
    assert past.due_date == date(2000, 1, 1)


@pytest.mark.parametrize(
    "value",
    ["2027-02-30", "31.01.2027", "2027-01-31T10:00:00", "2027-1-31", "", 20270131, 0, True],
)
def test_bad_due_dates(value: Any) -> None:
    with pytest.raises(ValidationError) as exc:
        TaskCreate.model_validate({"title": "x", "due_date": value})
    assert exc.value.errors()[0]["loc"] == ("due_date",)


def test_unknown_fields_ignored() -> None:
    assert TaskCreate.model_validate({"title": "x", "foo": 1}).title == "x"
