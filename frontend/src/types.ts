export type TeamRole = 'admin' | 'pm' | 'developer' | 'designer' | 'qa';
export type ProjectStatus = 'active' | 'on_hold' | 'completed';
export type StoryStatus = 'backlog' | 'todo' | 'in_progress' | 'in_review' | 'done';
export type TaskStatus = 'todo' | 'in_progress' | 'done';
export type Priority = 'low' | 'medium' | 'high' | 'critical';
export type JobStatus = 'pending' | 'running' | 'completed' | 'failed';

export interface TeamMember {
  id: number;
  name: string;
  email: string;
  role: TeamRole;
  created_at: string;
}

export interface TaskItem {
  id: number;
  story_id: number;
  title: string;
  description: string;
  status: TaskStatus;
  priority: Priority;
  assignee_id: number | null;
  assignee_name: string | null;
  estimated_hours: number;
  position: number;
  created_at: string;
  updated_at: string;
}

export interface UserStory {
  id: number;
  project_id: number;
  title: string;
  description: string;
  acceptance_criteria: string;
  status: StoryStatus;
  priority: Priority;
  story_points: number;
  assignee_id: number | null;
  assignee_name: string | null;
  position: number;
  created_at: string;
  updated_at: string;
  tasks: TaskItem[];
}

export interface ProjectSummary {
  id: number;
  key: string;
  name: string;
  description: string;
  status: ProjectStatus;
  story_count: number;
  completed_story_count: number;
  task_count: number;
  completed_task_count: number;
  created_at: string;
  updated_at: string;
}

export interface ProjectDetail extends ProjectSummary {
  stories: UserStory[];
}

export interface ProjectReportResult {
  project_id: number;
  project_key: string;
  project_name: string;
  project_status: string;
  generated_at: string;
  stories_total: number;
  stories_by_status: Record<string, number>;
  story_points_total: number;
  story_points_completed: number;
  points_completion_pct: number;
  tasks_total: number;
  tasks_done: number;
  tasks_by_status: Record<string, number>;
  estimated_hours_total: number;
  estimated_hours_completed: number;
  workload_by_member: Record<string, { tasks: number; done: number; hours: number }>;
}

export interface BackgroundJob {
  id: number;
  job_type: string;
  project_id: number;
  status: JobStatus;
  attempts: number;
  max_attempts: number;
  simulate_failures: number;
  last_error: string | null;
  result: ProjectReportResult | null;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
}

export interface ActivityLog {
  id: number;
  project_id: number;
  entity_type: string;
  entity_id: number;
  action: string;
  details: string;
  created_at: string;
}
