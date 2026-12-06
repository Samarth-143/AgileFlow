"""FastAPI application for the Agile Project Management Tool."""

from __future__ import annotations

import json
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Response, status
from fastapi.middleware.cors import CORSMiddleware

from .database import get_db, init_db, utc_now
from .schemas import (
    ActivityLogOut,
    BackgroundJobOut,
    ProjectCreate,
    ProjectDetailOut,
    ProjectSummaryOut,
    ProjectUpdate,
    ReportTriggerRequest,
    TaskCreate,
    TaskOut,
    TaskUpdate,
    TeamMemberCreate,
    TeamMemberOut,
    UserStoryCreate,
    UserStoryOut,
    UserStoryUpdate,
)
from .worker import BackgroundJobWorker


def _row_to_job(row: sqlite3.Row) -> BackgroundJobOut:
    result = json.loads(row["result_json"]) if row["result_json"] else None
    return BackgroundJobOut(
        id=row["id"],
        job_type=row["job_type"],
        project_id=row["project_id"],
        status=row["status"],
        attempts=row["attempts"],
        max_attempts=row["max_attempts"],
        simulate_failures=row["simulate_failures"],
        last_error=row["last_error"],
        result=result,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        completed_at=row["completed_at"],
    )


def _log_activity(
    conn: sqlite3.Connection,
    project_id: int,
    entity_type: str,
    entity_id: int,
    action: str,
    details: str,
) -> None:
    conn.execute(
        """
        INSERT INTO activity_logs (project_id, entity_type, entity_id, action, details, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (project_id, entity_type, entity_id, action, details, utc_now()),
    )


def _fetch_project_summary(conn: sqlite3.Connection, project_id: int) -> ProjectSummaryOut | None:
    row = conn.execute(
        """
        SELECT
            p.*,
            (SELECT COUNT(*) FROM user_stories s WHERE s.project_id = p.id) AS story_count,
            (SELECT COUNT(*) FROM user_stories s WHERE s.project_id = p.id AND s.status = 'done') AS completed_story_count,
            (SELECT COUNT(*) FROM tasks t JOIN user_stories s ON t.story_id = s.id WHERE s.project_id = p.id) AS task_count,
            (SELECT COUNT(*) FROM tasks t JOIN user_stories s ON t.story_id = s.id WHERE s.project_id = p.id AND t.status = 'done') AS completed_task_count
        FROM projects p
        WHERE p.id = ?
        """,
        (project_id,),
    ).fetchone()
    return ProjectSummaryOut(**dict(row)) if row else None


def create_app(
    db_path: Path | None = None,
    seed: bool = True,
    retry_base_delay: float = 1.0,
) -> FastAPI:
    """Create and configure the FastAPI application."""
    worker = BackgroundJobWorker(db_path=db_path, retry_base_delay=retry_base_delay)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        init_db(db_path=db_path, seed=seed)
        worker.start()
        try:
            yield
        finally:
            await worker.stop()

    app = FastAPI(
        title="Agile Project Management API",
        description=(
            "Lightweight agile project management API for small teams (3-10 users) "
            "supporting Project -> User Story -> Task hierarchy and async background report jobs."
        ),
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health", tags=["System"])
    def health_check() -> dict[str, str]:
        """Return API health status."""
        return {"status": "ok"}

    # ------------------------------------------------------------------
    # Team Members
    # ------------------------------------------------------------------
    @app.get("/api/team", response_model=list[TeamMemberOut], tags=["Team"])
    def list_team_members() -> list[TeamMemberOut]:
        """List all team members."""
        with get_db(db_path) as conn:
            rows = conn.execute("SELECT * FROM team_members ORDER BY id ASC").fetchall()
        return [TeamMemberOut(**dict(r)) for r in rows]

    @app.post(
        "/api/team",
        response_model=TeamMemberOut,
        status_code=status.HTTP_201_CREATED,
        tags=["Team"],
    )
    def create_team_member(payload: TeamMemberCreate) -> TeamMemberOut:
        """Add a new team member."""
        now = utc_now()
        with get_db(db_path) as conn:
            try:
                cur = conn.execute(
                    "INSERT INTO team_members (name, email, role, created_at) VALUES (?, ?, ?, ?)",
                    (payload.name.strip(), payload.email.strip().lower(), payload.role, now),
                )
            except sqlite3.IntegrityError as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="A team member with this email already exists.",
                ) from exc
            row = conn.execute(
                "SELECT * FROM team_members WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
        return TeamMemberOut(**dict(row))

    # ------------------------------------------------------------------
    # Projects
    # ------------------------------------------------------------------
    @app.get("/api/projects", response_model=list[ProjectSummaryOut], tags=["Projects"])
    def list_projects() -> list[ProjectSummaryOut]:
        """List all projects with story and task progress counts."""
        with get_db(db_path) as conn:
            rows = conn.execute(
                """
                SELECT
                    p.*,
                    (SELECT COUNT(*) FROM user_stories s WHERE s.project_id = p.id) AS story_count,
                    (SELECT COUNT(*) FROM user_stories s WHERE s.project_id = p.id AND s.status = 'done') AS completed_story_count,
                    (SELECT COUNT(*) FROM tasks t JOIN user_stories s ON t.story_id = s.id WHERE s.project_id = p.id) AS task_count,
                    (SELECT COUNT(*) FROM tasks t JOIN user_stories s ON t.story_id = s.id WHERE s.project_id = p.id AND t.status = 'done') AS completed_task_count
                FROM projects p
                ORDER BY p.id DESC
                """
            ).fetchall()
        return [ProjectSummaryOut(**dict(r)) for r in rows]

    @app.post(
        "/api/projects",
        response_model=ProjectSummaryOut,
        status_code=status.HTTP_201_CREATED,
        tags=["Projects"],
    )
    def create_project(payload: ProjectCreate) -> ProjectSummaryOut:
        """Create a new project."""
        now = utc_now()
        key = payload.key.strip().upper()
        with get_db(db_path) as conn:
            try:
                cur = conn.execute(
                    """
                    INSERT INTO projects (key, name, description, status, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (key, payload.name.strip(), payload.description.strip(), payload.status, now, now),
                )
            except sqlite3.IntegrityError as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Project key '{key}' already exists.",
                ) from exc
            project_id = int(cur.lastrowid)
            _log_activity(conn, project_id, "project", project_id, "created", f"Created project {key}")
            summary = _fetch_project_summary(conn, project_id)
        assert summary is not None
        return summary

    @app.get("/api/projects/{project_id}", response_model=ProjectDetailOut, tags=["Projects"])
    def get_project_detail(project_id: int) -> ProjectDetailOut:
        """Get a project with its full Project -> User Story -> Task hierarchy."""
        with get_db(db_path) as conn:
            summary = _fetch_project_summary(conn, project_id)
            if summary is None:
                raise HTTPException(status_code=404, detail="Project not found")

            story_rows = conn.execute(
                """
                SELECT s.*, m.name AS assignee_name
                FROM user_stories s
                LEFT JOIN team_members m ON s.assignee_id = m.id
                WHERE s.project_id = ?
                ORDER BY s.position ASC, s.id ASC
                """,
                (project_id,),
            ).fetchall()

            task_rows = conn.execute(
                """
                SELECT t.*, m.name AS assignee_name
                FROM tasks t
                JOIN user_stories s ON t.story_id = s.id
                LEFT JOIN team_members m ON t.assignee_id = m.id
                WHERE s.project_id = ?
                ORDER BY t.position ASC, t.id ASC
                """,
                (project_id,),
            ).fetchall()

        tasks_by_story: dict[int, list[TaskOut]] = {}
        for t in task_rows:
            task_obj = TaskOut(**dict(t))
            tasks_by_story.setdefault(task_obj.story_id, []).append(task_obj)

        stories: list[UserStoryOut] = []
        for s in story_rows:
            s_dict = dict(s)
            s_dict["tasks"] = tasks_by_story.get(s_dict["id"], [])
            stories.append(UserStoryOut(**s_dict))

        return ProjectDetailOut(**summary.model_dump(), stories=stories)

    @app.patch("/api/projects/{project_id}", response_model=ProjectSummaryOut, tags=["Projects"])
    def update_project(project_id: int, payload: ProjectUpdate) -> ProjectSummaryOut:
        """Update project metadata or status."""
        updates = payload.model_dump(exclude_unset=True)
        with get_db(db_path) as conn:
            existing = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            if existing is None:
                raise HTTPException(status_code=404, detail="Project not found")
            if updates:
                updates["updated_at"] = utc_now()
                set_clause = ", ".join(f"{k} = ?" for k in updates)
                conn.execute(
                    f"UPDATE projects SET {set_clause} WHERE id = ?",
                    (*updates.values(), project_id),
                )
                _log_activity(conn, project_id, "project", project_id, "updated", "Updated project details")
            summary = _fetch_project_summary(conn, project_id)
        assert summary is not None
        return summary

    @app.delete("/api/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Projects"])
    def delete_project(project_id: int) -> Response:
        """Delete a project and all its nested stories, tasks, and jobs."""
        with get_db(db_path) as conn:
            cur = conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
            if cur.rowcount == 0:
                raise HTTPException(status_code=404, detail="Project not found")
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    # ------------------------------------------------------------------
    # User Stories
    # ------------------------------------------------------------------
    @app.get(
        "/api/projects/{project_id}/stories",
        response_model=list[UserStoryOut],
        tags=["User Stories"],
    )
    def list_stories(project_id: int) -> list[UserStoryOut]:
        """List all user stories in a project along with their tasks."""
        return get_project_detail(project_id).stories

    @app.post(
        "/api/projects/{project_id}/stories",
        response_model=UserStoryOut,
        status_code=status.HTTP_201_CREATED,
        tags=["User Stories"],
    )
    def create_story(project_id: int, payload: UserStoryCreate) -> UserStoryOut:
        """Create a new user story inside a project."""
        now = utc_now()
        with get_db(db_path) as conn:
            if not conn.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone():
                raise HTTPException(status_code=404, detail="Project not found")
            if payload.assignee_id is not None:
                if not conn.execute("SELECT 1 FROM team_members WHERE id = ?", (payload.assignee_id,)).fetchone():
                    raise HTTPException(status_code=404, detail="Assignee not found")

            position = payload.position
            if position is None:
                max_pos = conn.execute(
                    "SELECT COALESCE(MAX(position), -1) FROM user_stories WHERE project_id = ?",
                    (project_id,),
                ).fetchone()[0]
                position = int(max_pos) + 1

            cur = conn.execute(
                """
                INSERT INTO user_stories (
                    project_id, title, description, acceptance_criteria,
                    status, priority, story_points, assignee_id, position, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    payload.title.strip(),
                    payload.description.strip(),
                    payload.acceptance_criteria.strip(),
                    payload.status,
                    payload.priority,
                    payload.story_points,
                    payload.assignee_id,
                    position,
                    now,
                    now,
                ),
            )
            story_id = int(cur.lastrowid)
            _log_activity(conn, project_id, "story", story_id, "created", f"Added story '{payload.title.strip()}'")
            row = conn.execute(
                """
                SELECT s.*, m.name AS assignee_name
                FROM user_stories s
                LEFT JOIN team_members m ON s.assignee_id = m.id
                WHERE s.id = ?
                """,
                (story_id,),
            ).fetchone()
        return UserStoryOut(**dict(row), tasks=[])

    @app.patch("/api/stories/{story_id}", response_model=UserStoryOut, tags=["User Stories"])
    def update_story(story_id: int, payload: UserStoryUpdate) -> UserStoryOut:
        """Update a user story's fields or workflow status."""
        updates = payload.model_dump(exclude_unset=True)
        with get_db(db_path) as conn:
            existing = conn.execute("SELECT * FROM user_stories WHERE id = ?", (story_id,)).fetchone()
            if existing is None:
                raise HTTPException(status_code=404, detail="User story not found")
            if updates.get("assignee_id") is not None:
                if not conn.execute("SELECT 1 FROM team_members WHERE id = ?", (updates["assignee_id"],)).fetchone():
                    raise HTTPException(status_code=404, detail="Assignee not found")
            if updates:
                updates["updated_at"] = utc_now()
                set_clause = ", ".join(f"{k} = ?" for k in updates)
                conn.execute(
                    f"UPDATE user_stories SET {set_clause} WHERE id = ?",
                    (*updates.values(), story_id),
                )
                _log_activity(
                    conn,
                    int(existing["project_id"]),
                    "story",
                    story_id,
                    "updated",
                    f"Updated story #{story_id}",
                )

            row = conn.execute(
                """
                SELECT s.*, m.name AS assignee_name
                FROM user_stories s
                LEFT JOIN team_members m ON s.assignee_id = m.id
                WHERE s.id = ?
                """,
                (story_id,),
            ).fetchone()
            task_rows = conn.execute(
                """
                SELECT t.*, m.name AS assignee_name
                FROM tasks t
                LEFT JOIN team_members m ON t.assignee_id = m.id
                WHERE t.story_id = ?
                ORDER BY t.position ASC, t.id ASC
                """,
                (story_id,),
            ).fetchall()
        return UserStoryOut(**dict(row), tasks=[TaskOut(**dict(t)) for t in task_rows])

    @app.delete("/api/stories/{story_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["User Stories"])
    def delete_story(story_id: int) -> Response:
        """Delete a user story and all of its tasks."""
        with get_db(db_path) as conn:
            existing = conn.execute("SELECT project_id, title FROM user_stories WHERE id = ?", (story_id,)).fetchone()
            if existing is None:
                raise HTTPException(status_code=404, detail="User story not found")
            conn.execute("DELETE FROM user_stories WHERE id = ?", (story_id,))
            _log_activity(
                conn,
                int(existing["project_id"]),
                "story",
                story_id,
                "deleted",
                f"Deleted story '{existing['title']}'",
            )
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    # ------------------------------------------------------------------
    # Tasks
    # ------------------------------------------------------------------
    @app.get("/api/stories/{story_id}/tasks", response_model=list[TaskOut], tags=["Tasks"])
    def list_tasks(story_id: int) -> list[TaskOut]:
        """List all tasks belonging to a user story."""
        with get_db(db_path) as conn:
            if not conn.execute("SELECT 1 FROM user_stories WHERE id = ?", (story_id,)).fetchone():
                raise HTTPException(status_code=404, detail="User story not found")
            rows = conn.execute(
                """
                SELECT t.*, m.name AS assignee_name
                FROM tasks t
                LEFT JOIN team_members m ON t.assignee_id = m.id
                WHERE t.story_id = ?
                ORDER BY t.position ASC, t.id ASC
                """,
                (story_id,),
            ).fetchall()
        return [TaskOut(**dict(r)) for r in rows]

    @app.post(
        "/api/stories/{story_id}/tasks",
        response_model=TaskOut,
        status_code=status.HTTP_201_CREATED,
        tags=["Tasks"],
    )
    def create_task(story_id: int, payload: TaskCreate) -> TaskOut:
        """Create a task under a user story."""
        now = utc_now()
        with get_db(db_path) as conn:
            story = conn.execute("SELECT project_id FROM user_stories WHERE id = ?", (story_id,)).fetchone()
            if story is None:
                raise HTTPException(status_code=404, detail="User story not found")
            if payload.assignee_id is not None:
                if not conn.execute("SELECT 1 FROM team_members WHERE id = ?", (payload.assignee_id,)).fetchone():
                    raise HTTPException(status_code=404, detail="Assignee not found")

            position = payload.position
            if position is None:
                max_pos = conn.execute(
                    "SELECT COALESCE(MAX(position), -1) FROM tasks WHERE story_id = ?",
                    (story_id,),
                ).fetchone()[0]
                position = int(max_pos) + 1

            cur = conn.execute(
                """
                INSERT INTO tasks (
                    story_id, title, description, status, priority,
                    assignee_id, estimated_hours, position, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    story_id,
                    payload.title.strip(),
                    payload.description.strip(),
                    payload.status,
                    payload.priority,
                    payload.assignee_id,
                    payload.estimated_hours,
                    position,
                    now,
                    now,
                ),
            )
            task_id = int(cur.lastrowid)
            _log_activity(
                conn,
                int(story["project_id"]),
                "task",
                task_id,
                "created",
                f"Added task '{payload.title.strip()}'",
            )
            row = conn.execute(
                """
                SELECT t.*, m.name AS assignee_name
                FROM tasks t
                LEFT JOIN team_members m ON t.assignee_id = m.id
                WHERE t.id = ?
                """,
                (task_id,),
            ).fetchone()
        return TaskOut(**dict(row))

    @app.patch("/api/tasks/{task_id}", response_model=TaskOut, tags=["Tasks"])
    def update_task(task_id: int, payload: TaskUpdate) -> TaskOut:
        """Update a task's status, assignee, estimate, or details."""
        updates = payload.model_dump(exclude_unset=True)
        with get_db(db_path) as conn:
            existing = conn.execute(
                """
                SELECT t.*, s.project_id
                FROM tasks t
                JOIN user_stories s ON t.story_id = s.id
                WHERE t.id = ?
                """,
                (task_id,),
            ).fetchone()
            if existing is None:
                raise HTTPException(status_code=404, detail="Task not found")
            if updates.get("assignee_id") is not None:
                if not conn.execute("SELECT 1 FROM team_members WHERE id = ?", (updates["assignee_id"],)).fetchone():
                    raise HTTPException(status_code=404, detail="Assignee not found")
            if updates:
                updates["updated_at"] = utc_now()
                set_clause = ", ".join(f"{k} = ?" for k in updates)
                conn.execute(
                    f"UPDATE tasks SET {set_clause} WHERE id = ?",
                    (*updates.values(), task_id),
                )
                _log_activity(
                    conn,
                    int(existing["project_id"]),
                    "task",
                    task_id,
                    "updated",
                    f"Updated task #{task_id}",
                )
            row = conn.execute(
                """
                SELECT t.*, m.name AS assignee_name
                FROM tasks t
                LEFT JOIN team_members m ON t.assignee_id = m.id
                WHERE t.id = ?
                """,
                (task_id,),
            ).fetchone()
        return TaskOut(**dict(row))

    @app.delete("/api/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Tasks"])
    def delete_task(task_id: int) -> Response:
        """Delete a task."""
        with get_db(db_path) as conn:
            existing = conn.execute(
                """
                SELECT t.title, s.project_id
                FROM tasks t
                JOIN user_stories s ON t.story_id = s.id
                WHERE t.id = ?
                """,
                (task_id,),
            ).fetchone()
            if existing is None:
                raise HTTPException(status_code=404, detail="Task not found")
            conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            _log_activity(
                conn,
                int(existing["project_id"]),
                "task",
                task_id,
                "deleted",
                f"Deleted task '{existing['title']}'",
            )
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    # ------------------------------------------------------------------
    # Async Background Jobs & Reports
    # ------------------------------------------------------------------
    @app.post(
        "/api/projects/{project_id}/reports",
        response_model=BackgroundJobOut,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["Async Jobs"],
    )
    def trigger_project_report(
        project_id: int,
        payload: ReportTriggerRequest | None = None,
    ) -> BackgroundJobOut:
        """Enqueue an asynchronous project progress report job."""
        req = payload or ReportTriggerRequest()
        now = utc_now()
        with get_db(db_path) as conn:
            if not conn.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone():
                raise HTTPException(status_code=404, detail="Project not found")
            cur = conn.execute(
                """
                INSERT INTO background_jobs (
                    job_type, project_id, status, attempts, max_attempts,
                    simulate_failures, created_at, updated_at
                ) VALUES (?, ?, 'pending', 0, ?, ?, ?, ?)
                """,
                (req.job_type, project_id, req.max_attempts, req.simulate_failures, now, now),
            )
            job_id = int(cur.lastrowid)
            _log_activity(conn, project_id, "job", job_id, "enqueued", "Queued async progress report")
            row = conn.execute("SELECT * FROM background_jobs WHERE id = ?", (job_id,)).fetchone()

        worker.notify()
        return _row_to_job(row)

    @app.get(
        "/api/projects/{project_id}/jobs",
        response_model=list[BackgroundJobOut],
        tags=["Async Jobs"],
    )
    def list_project_jobs(project_id: int) -> list[BackgroundJobOut]:
        """List recent background jobs for a project."""
        with get_db(db_path) as conn:
            if not conn.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone():
                raise HTTPException(status_code=404, detail="Project not found")
            rows = conn.execute(
                "SELECT * FROM background_jobs WHERE project_id = ? ORDER BY id DESC LIMIT 20",
                (project_id,),
            ).fetchall()
        return [_row_to_job(r) for r in rows]

    @app.get("/api/jobs/{job_id}", response_model=BackgroundJobOut, tags=["Async Jobs"])
    def get_job(job_id: int) -> BackgroundJobOut:
        """Get status and result of a specific background job."""
        with get_db(db_path) as conn:
            row = conn.execute("SELECT * FROM background_jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Job not found")
        return _row_to_job(row)

    @app.post("/api/jobs/{job_id}/retry", response_model=BackgroundJobOut, tags=["Async Jobs"])
    def retry_job(job_id: int) -> BackgroundJobOut:
        """Manually reset a failed job back to pending so it can be retried."""
        now = utc_now()
        with get_db(db_path) as conn:
            row = conn.execute("SELECT * FROM background_jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Job not found")
            if row["status"] in ("pending", "running"):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Job is already pending or running.",
                )
            conn.execute(
                """
                UPDATE background_jobs
                SET status = 'pending',
                    attempts = 0,
                    simulate_failures = 0,
                    last_error = NULL,
                    completed_at = NULL,
                    updated_at = ?
                WHERE id = ?
                """,
                (now, job_id),
            )
            updated = conn.execute("SELECT * FROM background_jobs WHERE id = ?", (job_id,)).fetchone()

        worker.notify()
        return _row_to_job(updated)

    # ------------------------------------------------------------------
    # Activity Log
    # ------------------------------------------------------------------
    @app.get(
        "/api/projects/{project_id}/activity",
        response_model=list[ActivityLogOut],
        tags=["Activity"],
    )
    def list_project_activity(project_id: int) -> list[ActivityLogOut]:
        """List recent activity events for a project."""
        with get_db(db_path) as conn:
            if not conn.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone():
                raise HTTPException(status_code=404, detail="Project not found")
            rows = conn.execute(
                "SELECT * FROM activity_logs WHERE project_id = ? ORDER BY id DESC LIMIT 30",
                (project_id,),
            ).fetchall()
        return [ActivityLogOut(**dict(r)) for r in rows]

    return app


app = create_app()
