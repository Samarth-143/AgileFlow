"""Pydantic request and response schemas for the Agile Project Management API."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field

TeamRole = Literal["admin", "pm", "developer", "designer", "qa"]
ProjectStatus = Literal["active", "on_hold", "completed"]
StoryStatus = Literal["backlog", "todo", "in_progress", "in_review", "done"]
TaskStatus = Literal["todo", "in_progress", "done"]
Priority = Literal["low", "medium", "high", "critical"]
JobStatus = Literal["pending", "running", "completed", "failed"]


class TeamMemberCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    email: str = Field(min_length=5, max_length=120)
    role: TeamRole = "developer"


class TeamMemberOut(BaseModel):
    id: int
    name: str
    email: str
    role: TeamRole
    created_at: str


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=2000)
    status: TaskStatus = "todo"
    priority: Priority = "medium"
    assignee_id: int | None = None
    estimated_hours: float = Field(default=2.0, ge=0.0, le=500.0)
    position: int | None = None


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    status: TaskStatus | None = None
    priority: Priority | None = None
    assignee_id: int | None = None
    estimated_hours: float | None = Field(default=None, ge=0.0, le=500.0)
    position: int | None = None


class TaskOut(BaseModel):
    id: int
    story_id: int
    title: str
    description: str
    status: TaskStatus
    priority: Priority
    assignee_id: int | None
    assignee_name: str | None = None
    estimated_hours: float
    position: int
    created_at: str
    updated_at: str


class UserStoryCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    acceptance_criteria: str = Field(default="", max_length=4000)
    status: StoryStatus = "backlog"
    priority: Priority = "medium"
    story_points: int = Field(default=3, ge=0, le=100)
    assignee_id: int | None = None
    position: int | None = None


class UserStoryUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    acceptance_criteria: str | None = Field(default=None, max_length=4000)
    status: StoryStatus | None = None
    priority: Priority | None = None
    story_points: int | None = Field(default=None, ge=0, le=100)
    assignee_id: int | None = None
    position: int | None = None


class UserStoryOut(BaseModel):
    id: int
    project_id: int
    title: str
    description: str
    acceptance_criteria: str
    status: StoryStatus
    priority: Priority
    story_points: int
    assignee_id: int | None
    assignee_name: str | None = None
    position: int
    created_at: str
    updated_at: str
    tasks: list[TaskOut] = Field(default_factory=list)


class ProjectCreate(BaseModel):
    key: str = Field(min_length=2, max_length=10, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=2000)
    status: ProjectStatus = "active"


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    status: ProjectStatus | None = None


class ProjectSummaryOut(BaseModel):
    id: int
    key: str
    name: str
    description: str
    status: ProjectStatus
    story_count: int = 0
    completed_story_count: int = 0
    task_count: int = 0
    completed_task_count: int = 0
    created_at: str
    updated_at: str


class ProjectDetailOut(ProjectSummaryOut):
    stories: list[UserStoryOut] = Field(default_factory=list)


class ReportTriggerRequest(BaseModel):
    job_type: Literal["project_report"] = "project_report"
    max_attempts: int = Field(default=3, ge=1, le=5)
    simulate_failures: int = Field(
        default=0,
        ge=0,
        le=5,
        description="Optional count of simulated transient failures to demonstrate retry handling.",
    )


class BackgroundJobOut(BaseModel):
    id: int
    job_type: str
    project_id: int
    status: JobStatus
    attempts: int
    max_attempts: int
    simulate_failures: int
    last_error: str | None
    result: dict[str, Any] | None = None
    created_at: str
    updated_at: str
    completed_at: str | None


class ActivityLogOut(BaseModel):
    id: int
    project_id: int
    entity_type: str
    entity_id: int
    action: str
    details: str
    created_at: str
