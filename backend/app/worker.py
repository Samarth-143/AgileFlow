"""Asynchronous background job worker with retry and exponential backoff."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

from .database import get_db, utc_now

logger = logging.getLogger(__name__)


class BackgroundJobWorker:
    """In-process async worker backed by the SQLite `background_jobs` table."""

    def __init__(self, db_path: Path | None = None, retry_base_delay: float = 1.0) -> None:
        self.db_path = db_path
        self.retry_base_delay = retry_base_delay
        self._wakeup: asyncio.Event | None = None
        self._stop_event: asyncio.Event | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        """Start the background worker loop if not already running."""
        if self._task is None or self._task.done():
            self._loop = asyncio.get_running_loop()
            self._wakeup = asyncio.Event()
            self._stop_event = asyncio.Event()
            self._task = asyncio.create_task(self._run_loop(), name="agile-bg-worker")
            self._wakeup.set()

    async def stop(self) -> None:
        """Gracefully stop the background worker loop."""
        if self._stop_event is not None:
            self._stop_event.set()
        if self._wakeup is not None:
            self._wakeup.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await asyncio.wait_for(self._task, timeout=2.0)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                pass
            self._task = None

    def notify(self) -> None:
        """Wake the worker immediately when a new job is enqueued or retried."""
        if self._loop is not None and self._wakeup is not None:
            try:
                self._loop.call_soon_threadsafe(self._wakeup.set)
            except RuntimeError:
                pass

    async def _run_loop(self) -> None:
        assert self._stop_event is not None and self._wakeup is not None
        while not self._stop_event.is_set():
            processed = await self._process_next_pending_job()
            if processed:
                continue
            self._wakeup.clear()
            if self._stop_event.is_set():
                break
            try:
                await asyncio.wait_for(self._wakeup.wait(), timeout=2.0)
            except asyncio.TimeoutError:
                pass

    async def _process_next_pending_job(self) -> bool:
        job_row = self._claim_next_job()
        if job_row is None:
            return False

        job_id = int(job_row["id"])
        project_id = int(job_row["project_id"])
        attempts = int(job_row["attempts"])
        max_attempts = int(job_row["max_attempts"])
        simulate_failures = int(job_row["simulate_failures"])

        try:
            # Brief async yield to simulate real I/O work (report aggregation / export).
            await asyncio.sleep(0.25)

            if simulate_failures > 0 and attempts <= simulate_failures:
                raise RuntimeError(
                    f"Simulated transient report export error on attempt {attempts}/{max_attempts}"
                )

            report = self._build_project_report(project_id)
            now = utc_now()
            with get_db(self.db_path) as conn:
                conn.execute(
                    """
                    UPDATE background_jobs
                    SET status = 'completed',
                        result_json = ?,
                        last_error = NULL,
                        updated_at = ?,
                        completed_at = ?
                    WHERE id = ?
                    """,
                    (json.dumps(report), now, now, job_id),
                )
                conn.execute(
                    """
                    INSERT INTO activity_logs (project_id, entity_type, entity_id, action, details, created_at)
                    VALUES (?, 'job', ?, 'completed', ?, ?)
                    """,
                    (project_id, job_id, f"Progress report generated on attempt {attempts}", now),
                )
            return True

        except Exception as exc:
            error_msg = str(exc)
            logger.warning("Background job %s failed on attempt %s: %s", job_id, attempts, error_msg)
            now = utc_now()

            if attempts < max_attempts:
                backoff = self.retry_base_delay * (2 ** (attempts - 1))
                with get_db(self.db_path) as conn:
                    conn.execute(
                        """
                        UPDATE background_jobs
                        SET status = 'pending',
                            last_error = ?,
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (f"{error_msg} (retrying in {backoff:.1f}s)", now, job_id),
                    )
                await asyncio.sleep(backoff)
                self.notify()
            else:
                with get_db(self.db_path) as conn:
                    conn.execute(
                        """
                        UPDATE background_jobs
                        SET status = 'failed',
                            last_error = ?,
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (error_msg, now, job_id),
                    )
                    conn.execute(
                        """
                        INSERT INTO activity_logs (project_id, entity_type, entity_id, action, details, created_at)
                        VALUES (?, 'job', ?, 'failed', ?, ?)
                        """,
                        (project_id, job_id, f"Report job failed permanently: {error_msg}", now),
                    )
            return True

    def _claim_next_job(self) -> dict[str, Any] | None:
        with get_db(self.db_path) as conn:
            row = conn.execute(
                """
                SELECT * FROM background_jobs
                WHERE status = 'pending'
                ORDER BY id ASC
                LIMIT 1
                """
            ).fetchone()
            if row is None:
                return None

            now = utc_now()
            new_attempts = int(row["attempts"]) + 1
            conn.execute(
                """
                UPDATE background_jobs
                SET status = 'running',
                    attempts = ?,
                    updated_at = ?
                WHERE id = ? AND status = 'pending'
                """,
                (new_attempts, now, row["id"]),
            )
            updated = conn.execute(
                "SELECT * FROM background_jobs WHERE id = ?", (row["id"],)
            ).fetchone()
            return dict(updated) if updated else None

    def _build_project_report(self, project_id: int) -> dict[str, Any]:
        with get_db(self.db_path) as conn:
            project = conn.execute(
                "SELECT id, key, name, status FROM projects WHERE id = ?", (project_id,)
            ).fetchone()
            if project is None:
                raise ValueError(f"Project {project_id} no longer exists")

            stories = conn.execute(
                "SELECT status, story_points FROM user_stories WHERE project_id = ?",
                (project_id,),
            ).fetchall()

            tasks = conn.execute(
                """
                SELECT t.status, t.estimated_hours, COALESCE(m.name, 'Unassigned') AS assignee_name
                FROM tasks t
                JOIN user_stories s ON t.story_id = s.id
                LEFT JOIN team_members m ON t.assignee_id = m.id
                WHERE s.project_id = ?
                """,
                (project_id,),
            ).fetchall()

        story_by_status: dict[str, int] = {}
        total_points = 0
        completed_points = 0
        for s in stories:
            st = s["status"]
            pts = int(s["story_points"])
            story_by_status[st] = story_by_status.get(st, 0) + 1
            total_points += pts
            if st == "done":
                completed_points += pts

        task_by_status: dict[str, int] = {}
        workload_by_member: dict[str, dict[str, Any]] = {}
        total_hours = 0.0
        completed_hours = 0.0
        for t in tasks:
            st = t["status"]
            hrs = float(t["estimated_hours"])
            member = str(t["assignee_name"])
            task_by_status[st] = task_by_status.get(st, 0) + 1
            total_hours += hrs
            if st == "done":
                completed_hours += hrs
            entry = workload_by_member.setdefault(member, {"tasks": 0, "done": 0, "hours": 0.0})
            entry["tasks"] += 1
            entry["hours"] = round(entry["hours"] + hrs, 1)
            if st == "done":
                entry["done"] += 1

        total_tasks = len(tasks)
        done_tasks = task_by_status.get("done", 0)
        completion_pct = round((completed_points / total_points) * 100, 1) if total_points > 0 else 0.0

        return {
            "project_id": project["id"],
            "project_key": project["key"],
            "project_name": project["name"],
            "project_status": project["status"],
            "generated_at": utc_now(),
            "stories_total": len(stories),
            "stories_by_status": story_by_status,
            "story_points_total": total_points,
            "story_points_completed": completed_points,
            "points_completion_pct": completion_pct,
            "tasks_total": total_tasks,
            "tasks_done": done_tasks,
            "tasks_by_status": task_by_status,
            "estimated_hours_total": round(total_hours, 1),
            "estimated_hours_completed": round(completed_hours, 1),
            "workload_by_member": workload_by_member,
        }
