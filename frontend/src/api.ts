import type {
  ActivityLog,
  BackgroundJob,
  Priority,
  ProjectDetail,
  ProjectStatus,
  ProjectSummary,
  StoryStatus,
  TaskItem,
  TaskStatus,
  TeamMember,
  TeamRole,
  UserStory,
} from './types';

const BASE = '/api';

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
    ...init,
  });
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) {
        message = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail);
      }
    } catch {
      // ignore json parse error
    }
    throw new Error(message);
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return res.json() as Promise<T>;
}

export const api = {
  listTeam: () => request<TeamMember[]>('/team'),
  createTeamMember: (data: { name: string; email: string; role: TeamRole }) =>
    request<TeamMember>('/team', { method: 'POST', body: JSON.stringify(data) }),

  listProjects: () => request<ProjectSummary[]>('/projects'),
  createProject: (data: { key: string; name: string; description: string; status?: ProjectStatus }) =>
    request<ProjectSummary>('/projects', { method: 'POST', body: JSON.stringify(data) }),
  getProject: (projectId: number) => request<ProjectDetail>(`/projects/${projectId}`),
  updateProject: (projectId: number, data: Partial<{ name: string; description: string; status: ProjectStatus }>) =>
    request<ProjectSummary>(`/projects/${projectId}`, { method: 'PATCH', body: JSON.stringify(data) }),
  deleteProject: (projectId: number) =>
    request<void>(`/projects/${projectId}`, { method: 'DELETE' }),

  createStory: (
    projectId: number,
    data: {
      title: string;
      description?: string;
      acceptance_criteria?: string;
      status?: StoryStatus;
      priority?: Priority;
      story_points?: number;
      assignee_id?: number | null;
    },
  ) => request<UserStory>(`/projects/${projectId}/stories`, { method: 'POST', body: JSON.stringify(data) }),
  updateStory: (
    storyId: number,
    data: Partial<{
      title: string;
      description: string;
      acceptance_criteria: string;
      status: StoryStatus;
      priority: Priority;
      story_points: number;
      assignee_id: number | null;
    }>,
  ) => request<UserStory>(`/stories/${storyId}`, { method: 'PATCH', body: JSON.stringify(data) }),
  deleteStory: (storyId: number) =>
    request<void>(`/stories/${storyId}`, { method: 'DELETE' }),

  createTask: (
    storyId: number,
    data: {
      title: string;
      description?: string;
      status?: TaskStatus;
      priority?: Priority;
      assignee_id?: number | null;
      estimated_hours?: number;
    },
  ) => request<TaskItem>(`/stories/${storyId}/tasks`, { method: 'POST', body: JSON.stringify(data) }),
  updateTask: (
    taskId: number,
    data: Partial<{
      title: string;
      description: string;
      status: TaskStatus;
      priority: Priority;
      assignee_id: number | null;
      estimated_hours: number;
    }>,
  ) => request<TaskItem>(`/tasks/${taskId}`, { method: 'PATCH', body: JSON.stringify(data) }),
  deleteTask: (taskId: number) =>
    request<void>(`/tasks/${taskId}`, { method: 'DELETE' }),

  triggerReport: (projectId: number, data: { max_attempts?: number; simulate_failures?: number } = {}) =>
    request<BackgroundJob>(`/projects/${projectId}/reports`, {
      method: 'POST',
      body: JSON.stringify({ job_type: 'project_report', ...data }),
    }),
  listProjectJobs: (projectId: number) => request<BackgroundJob[]>(`/projects/${projectId}/jobs`),
  retryJob: (jobId: number) => request<BackgroundJob>(`/jobs/${jobId}/retry`, { method: 'POST' }),
  listActivity: (projectId: number) => request<ActivityLog[]>(`/projects/${projectId}/activity`),
};
