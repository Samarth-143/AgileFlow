# AgileFlow

A simple full-stack agile project management app for small teams (3–10 users) with a **Project → User Story → Task** hierarchy, SQLite persistence, and an asynchronous background report workflow.

## Stack

- **Backend**: Python, FastAPI, SQLite (`backend/`)
- **Frontend**: React, TypeScript, Vite (`frontend/`)

## Quick Start

### 1. Backend
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```
- API: `http://127.0.0.1:8000`
- Swagger API Docs: `http://127.0.0.1:8000/docs`

### 2. Frontend
```powershell
cd frontend
npm install
npm run dev
```
- App: `http://localhost:5173`

### 3. Tests
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

## Core Design

- **Hierarchy**: `projects` → `user_stories` → `tasks` (with `ON DELETE CASCADE`), plus `team_members` and `activity_logs` in SQLite (`backend/data/agile_pm.db`). Sample data is seeded automatically on first run.
- **Async Background Workflow**: `POST /api/projects/{id}/reports` queues a `project_report` job in SQLite (`202 Accepted`) and processes it in `BackgroundJobWorker`.
  - **Retries**: Failed jobs retry automatically with exponential backoff (`1s`, `2s`, `4s`) up to `max_attempts` (default `3`).
  - **Failure Recovery**: Permanently failed jobs can be retried manually (`POST /api/jobs/{id}/retry`), and any `running` jobs are reset to `pending` on server restart.
  - **Demo Toggle**: Use the UI *"Simulate 1st-attempt failure"* checkbox (or `simulate_failures` in the API) to test retry behavior.

## Main API Endpoints

- `GET/POST /api/team` — List or add team members
- `GET/POST /api/projects` and `GET/PATCH/DELETE /api/projects/{id}` — Manage projects and view full hierarchy
- `GET/POST /api/projects/{id}/stories` and `PATCH/DELETE /api/stories/{id}` — Manage user stories
- `GET/POST /api/stories/{id}/tasks` and `PATCH/DELETE /api/tasks/{id}` — Manage tasks
- `POST /api/projects/{id}/reports`, `GET /api/projects/{id}/jobs`, `POST /api/jobs/{id}/retry` — Async reports and retries
- `GET /api/projects/{id}/activity` — Recent project activity
