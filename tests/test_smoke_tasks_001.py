"""Smoke tests for AC-001.1 and AC-001.3 (reach the service only via SMOKE_BASE_URL)."""

from __future__ import annotations

import json
import urllib.request
import uuid

import pytest


@pytest.mark.smoke
@pytest.mark.writes
def test_smoke_create_task(smoke_base_url: str) -> None:  # AC-001.1
    title = f"smoke-{uuid.uuid4()}"
    req = urllib.request.Request(
        smoke_base_url + "/tasks",
        data=json.dumps({"title": title, "due_date": "2027-01-31"}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as response:
        assert response.status == 201
        body = json.load(response)
    assert isinstance(body["id"], str) and body["id"]
    assert body["title"] == title
    assert body["due_date"] == "2027-01-31"


@pytest.mark.smoke
def test_smoke_list_tasks(smoke_base_url: str) -> None:  # AC-001.3
    with urllib.request.urlopen(smoke_base_url + "/tasks", timeout=10) as response:
        assert response.status == 200
        body = json.load(response)
    assert isinstance(body, list)
    ids = [t["id"] for t in body]
    assert len(ids) == len(set(ids))
