"""SQLite database connection, schema management, and initial seed data."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "agile_pm.db"


def get_db_path() -> Path:
    """Return the configured SQLite database path."""
    env_path = os.getenv("AGILE_DB_PATH")
    return Path(env_path) if env_path else DEFAULT_DB_PATH


def utc_now() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def create_connection(db_path: Path | None = None) -> sqlite3.Connection:
    """Create a configured SQLite connection with foreign keys enabled."""
    target = db_path or get_db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def get_db(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Yield a database connection that commits on success or rolls back on error."""
    conn = create_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS team_members (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL DEFAULT 'developer',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_stories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    acceptance_criteria TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'backlog',
    priority TEXT NOT NULL DEFAULT 'medium',
    story_points INTEGER NOT NULL DEFAULT 3,
    assignee_id INTEGER,
    position INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY (assignee_id) REFERENCES team_members(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    story_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'todo',
    priority TEXT NOT NULL DEFAULT 'medium',
    assignee_id INTEGER,
    estimated_hours REAL NOT NULL DEFAULT 2.0,
    position INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (story_id) REFERENCES user_stories(id) ON DELETE CASCADE,
    FOREIGN KEY (assignee_id) REFERENCES team_members(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS background_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_type TEXT NOT NULL DEFAULT 'project_report',
    project_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    simulate_failures INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    result_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    completed_at TEXT,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS activity_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    details TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_stories_project ON user_stories(project_id, position);
CREATE INDEX IF NOT EXISTS idx_tasks_story ON tasks(story_id, position);
CREATE INDEX IF NOT EXISTS idx_jobs_project ON background_jobs(project_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_activity_project ON activity_logs(project_id, created_at DESC);
"""


def init_db(db_path: Path | None = None, seed: bool = True) -> None:
    """Initialize database schema and optionally seed sample data if empty."""
    with get_db(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        # Recover any jobs that were mid-flight if the server restarted unexpectedly.
        conn.execute(
            """
            UPDATE background_jobs
            SET status = 'pending',
                last_error = COALESCE(last_error, 'Recovered after server restart'),
                updated_at = ?
            WHERE status = 'running'
            """,
            (utc_now(),),
        )
        if seed:
            _seed_if_empty(conn)


def _seed_if_empty(conn: sqlite3.Connection) -> None:
    """Populate initial team members and sample agile project data on first run."""
    existing_projects = conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
    if existing_projects > 0:
        return

    now = utc_now()
    members = [
        ("Aarav Mehta", "aarav@team.local", "pm"),
        ("Maya Lin", "maya@team.local", "developer"),
        ("Rohan Patel", "rohan@team.local", "developer"),
        ("Elena Vance", "elena@team.local", "designer"),
    ]
    conn.executemany(
        "INSERT INTO team_members (name, email, role, created_at) VALUES (?, ?, ?, ?)",
        [(n, e, r, now) for n, e, r in members],
    )

    cur = conn.execute(
        """
        INSERT INTO projects (key, name, description, status, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            "AGL",
            "Team Portal v1",
            "Core customer-facing portal and internal agile workflow tracker.",
            "active",
            now,
            now,
        ),
    )
    project_id = cur.lastrowid

    stories = [
        (
            project_id,
            "User authentication & team workspace",
            "Allow team members to sign in and access their shared project workspace.",
            "Users can log in with email and see assigned projects.",
            "done",
            "high",
            5,
            2,
            0,
        ),
        (
            project_id,
            "Hierarchical backlog & story board",
            "Enable organizing work into User Stories and Tasks with status tracking.",
            "Stories can be created, prioritized, and moved across workflow columns.",
            "in_progress",
            "critical",
            8,
            3,
            1,
        ),
        (
            project_id,
            "Async sprint progress report export",
            "Generate project health summaries in the background without blocking UI.",
            "Report job runs asynchronously with retry support and displays summary.",
            "todo",
            "medium",
            3,
            4,
            2,
        ),
    ]

    story_ids: list[int] = []
    for s in stories:
        s_cur = conn.execute(
            """
            INSERT INTO user_stories (
                project_id, title, description, acceptance_criteria,
                status, priority, story_points, assignee_id, position, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (*s, now, now),
        )
        story_ids.append(int(s_cur.lastrowid))

    tasks = [
        (story_ids[0], "Design login form & validation", "Responsive email/password form", "done", "medium", 4, 3.0, 0),
        (story_ids[0], "Implement session middleware", "Verify user tokens on API routes", "done", "high", 2, 4.0, 1),
        (story_ids[1], "Build Project -> Story -> Task SQLite schema", "Foreign keys with cascade delete", "done", "high", 2, 2.5, 0),
        (story_ids[1], "Create Kanban board drag/status controls", "Move stories across workflow states", "in_progress", "high", 3, 5.0, 1),
        (story_ids[1], "Add inline task creation & hours estimate", "Quick-add tasks under any story", "todo", "medium", 3, 2.0, 2),
        (story_ids[2], "Implement background job queue & retry worker", "Exponential backoff up to 3 attempts", "todo", "high", 2, 4.0, 0),
    ]
    for t in tasks:
        conn.execute(
            """
            INSERT INTO tasks (
                story_id, title, description, status, priority,
                assignee_id, estimated_hours, position, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (*t, now, now),
        )

    conn.execute(
        """
        INSERT INTO activity_logs (project_id, entity_type, entity_id, action, details, created_at)
        VALUES (?, 'project', ?, 'created', 'Seeded initial Team Portal v1 project', ?)
        """,
        (project_id, project_id, now),
    )
