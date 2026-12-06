"""Integration tests for the Agile Project Management API and async worker."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture()
def client(tmp_path: Path):
    db_file = tmp_path / "test_agile.db"
    app = create_app(db_path=db_file, seed=True, retry_base_delay=0.05)
    with TestClient(app) as test_client:
        yield test_client


def _wait_for_job(client: TestClient, job_id: int, timeout: float = 5.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        res = client.get(f"/api/jobs/{job_id}")
        assert res.status_code == 200
        data = res.json()
        if data["status"] in ("completed", "failed"):
            return data
        time.sleep(0.05)
    raise AssertionError(f"Job {job_id} did not finish within {timeout}s")


def test_health_and_seed(client: TestClient) -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    projects = client.get("/api/projects").json()
    assert len(projects) == 1
    assert projects[0]["key"] == "AGL"
    assert projects[0]["story_count"] == 3
    assert projects[0]["task_count"] == 6

    team = client.get("/api/team").json()
    assert len(team) == 4


def test_hierarchy_crud_and_cascade_delete(client: TestClient) -> None:
    # Create project
    p_res = client.post(
        "/api/projects",
        json={"key": "MVP", "name": "Mobile MVP", "description": "Initial release"},
    )
    assert p_res.status_code == 201
    project_id = p_res.json()["id"]

    # Create story
    s_res = client.post(
        f"/api/projects/{project_id}/stories",
        json={
            "title": "Push notifications",
            "story_points": 5,
            "priority": "high",
            "status": "todo",
        },
    )
    assert s_res.status_code == 201
    story_id = s_res.json()["id"]

    # Create task under story
    t_res = client.post(
        f"/api/stories/{story_id}/tasks",
        json={"title": "Configure FCM", "estimated_hours": 3.5, "priority": "high"},
    )
    assert t_res.status_code == 201
    task_id = t_res.json()["id"]

    # Update task & story
    t_upd = client.patch(f"/api/tasks/{task_id}", json={"status": "done"})
    assert t_upd.status_code == 200
    assert t_upd.json()["status"] == "done"

    s_upd = client.patch(f"/api/stories/{story_id}", json={"status": "done"})
    assert s_upd.status_code == 200
    assert s_upd.json()["status"] == "done"

    # Verify nested hierarchy
    detail = client.get(f"/api/projects/{project_id}").json()
    assert detail["completed_story_count"] == 1
    assert detail["completed_task_count"] == 1
    assert detail["stories"][0]["tasks"][0]["id"] == task_id

    # Delete project cascades to stories and tasks
    del_res = client.delete(f"/api/projects/{project_id}")
    assert del_res.status_code == 204
    assert client.get(f"/api/projects/{project_id}").status_code == 404
    assert client.get(f"/api/stories/{story_id}/tasks").status_code == 404


def test_async_report_success_and_retry_recovery(client: TestClient) -> None:
    project_id = client.get("/api/projects").json()[0]["id"]

    # Trigger normal async report
    r1 = client.post(f"/api/projects/{project_id}/reports", json={})
    assert r1.status_code == 202
    job1 = _wait_for_job(client, r1.json()["id"])
    assert job1["status"] == "completed"
    assert job1["attempts"] == 1
    assert job1["result"]["project_key"] == "AGL"
    assert job1["result"]["stories_total"] == 3

    # Trigger job that fails once transiently, then succeeds on retry
    r2 = client.post(
        f"/api/projects/{project_id}/reports",
        json={"max_attempts": 3, "simulate_failures": 1},
    )
    assert r2.status_code == 202
    job2 = _wait_for_job(client, r2.json()["id"])
    assert job2["status"] == "completed"
    assert job2["attempts"] == 2
    assert job2["last_error"] is None


def test_async_report_permanent_failure_and_manual_retry(client: TestClient) -> None:
    project_id = client.get("/api/projects").json()[0]["id"]

    r = client.post(
        f"/api/projects/{project_id}/reports",
        json={"max_attempts": 2, "simulate_failures": 5},
    )
    assert r.status_code == 202
    job_id = r.json()["id"]

    failed_job = _wait_for_job(client, job_id)
    assert failed_job["status"] == "failed"
    assert failed_job["attempts"] == 2
    assert "Simulated transient report export error" in failed_job["last_error"]

    # Manual retry clears simulated failure flag and succeeds
    retry_res = client.post(f"/api/jobs/{job_id}/retry")
    assert retry_res.status_code == 200
    retried_job = _wait_for_job(client, job_id)
    assert retried_job["status"] == "completed"
    assert retried_job["attempts"] == 1
