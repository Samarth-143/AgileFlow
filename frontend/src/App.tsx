import { FormEvent, useCallback, useEffect, useMemo, useState } from 'react';
import {
  Activity,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  FileBarChart2,
  FolderKanban,
  Layers,
  LayoutGrid,
  Plus,
  RefreshCw,
  Trash2,
  Users,
  X,
} from 'lucide-react';
import { api } from './api';
import type {
  ActivityLog,
  BackgroundJob,
  Priority,
  ProjectDetail,
  ProjectReportResult,
  ProjectStatus,
  ProjectSummary,
  StoryStatus,
  TaskStatus,
  TeamMember,
  TeamRole,
} from './types';

const STORY_STATUSES: { value: StoryStatus; label: string }[] = [
  { value: 'backlog', label: 'Backlog' },
  { value: 'todo', label: 'To Do' },
  { value: 'in_progress', label: 'In Progress' },
  { value: 'in_review', label: 'In Review' },
  { value: 'done', label: 'Done' },
];

const TASK_STATUSES: { value: TaskStatus; label: string }[] = [
  { value: 'todo', label: 'To Do' },
  { value: 'in_progress', label: 'In Progress' },
  { value: 'done', label: 'Done' },
];

const PRIORITIES: Priority[] = ['low', 'medium', 'high', 'critical'];

export default function App() {
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<number | null>(null);
  const [projectDetail, setProjectDetail] = useState<ProjectDetail | null>(null);
  const [team, setTeam] = useState<TeamMember[]>([]);
  const [jobs, setJobs] = useState<BackgroundJob[]>([]);
  const [activity, setActivity] = useState<ActivityLog[]>([]);

  const [activeTab, setActiveTab] = useState<'hierarchy' | 'board' | 'async'>('hierarchy');
  const [expandedStories, setExpandedStories] = useState<Record<number, boolean>>({});
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  // Modals
  const [showNewProject, setShowNewProject] = useState(false);
  const [showNewStory, setShowNewStory] = useState(false);
  const [showTeamModal, setShowTeamModal] = useState(false);
  const [activeReport, setActiveReport] = useState<ProjectReportResult | null>(null);

  // Async report simulation toggle
  const [simulateTransientFailure, setSimulateTransientFailure] = useState(false);

  // Inline task draft per storyId
  const [taskDrafts, setTaskDrafts] = useState<Record<number, { title: string; hours: string }>>({});

  const loadBootstrap = useCallback(async () => {
    try {
      setLoading(true);
      const [projList, teamList] = await Promise.all([api.listProjects(), api.listTeam()]);
      setProjects(projList);
      setTeam(teamList);
      if (projList.length > 0) {
        setSelectedProjectId((prev) =>
          prev && projList.some((p) => p.id === prev) ? prev : projList[0].id,
        );
      } else {
        setSelectedProjectId(null);
        setProjectDetail(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load workspace');
    } finally {
      setLoading(false);
    }
  }, []);

  const loadProjectData = useCallback(async (projectId: number) => {
    try {
      const [detail, jobList, actList] = await Promise.all([
        api.getProject(projectId),
        api.listProjectJobs(projectId),
        api.listActivity(projectId),
      ]);
      setProjectDetail(detail);
      setJobs(jobList);
      setActivity(actList);
      setExpandedStories((prev) => {
        const next = { ...prev };
        for (const s of detail.stories) {
          if (next[s.id] === undefined) next[s.id] = true;
        }
        return next;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load project');
    }
  }, []);

  useEffect(() => {
    void loadBootstrap();
  }, [loadBootstrap]);

  useEffect(() => {
    if (selectedProjectId !== null) {
      void loadProjectData(selectedProjectId);
    }
  }, [selectedProjectId, loadProjectData]);

  // Poll jobs while any job is pending or running
  const hasActiveJobs = useMemo(
    () => jobs.some((j) => j.status === 'pending' || j.status === 'running'),
    [jobs],
  );

  useEffect(() => {
    if (!hasActiveJobs || selectedProjectId === null) return;
    const timer = window.setInterval(() => {
      void Promise.all([
        api.listProjectJobs(selectedProjectId),
        api.listActivity(selectedProjectId),
      ]).then(([jobList, actList]) => {
        setJobs(jobList);
        setActivity(actList);
      });
    }, 1000);
    return () => window.clearInterval(timer);
  }, [hasActiveJobs, selectedProjectId]);

  const refreshAll = async () => {
    const projList = await api.listProjects();
    setProjects(projList);
    if (selectedProjectId !== null) {
      await loadProjectData(selectedProjectId);
    }
  };

  const handleProjectStatusChange = async (status: ProjectStatus) => {
    if (!projectDetail) return;
    await api.updateProject(projectDetail.id, { status });
    await refreshAll();
  };

  const handleDeleteProject = async (projectId: number) => {
    await api.deleteProject(projectId);
    await loadBootstrap();
  };

  const handleStoryUpdate = async (
    storyId: number,
    patch: Partial<{ status: StoryStatus; priority: Priority; assignee_id: number | null }>,
  ) => {
    await api.updateStory(storyId, patch);
    await refreshAll();
  };

  const handleDeleteStory = async (storyId: number) => {
    await api.deleteStory(storyId);
    await refreshAll();
  };

  const handleCreateTask = async (e: FormEvent, storyId: number) => {
    e.preventDefault();
    const draft = taskDrafts[storyId];
    if (!draft?.title.trim()) return;
    await api.createTask(storyId, {
      title: draft.title.trim(),
      estimated_hours: Number(draft.hours) || 2,
    });
    setTaskDrafts((prev) => ({ ...prev, [storyId]: { title: '', hours: '2' } }));
    await refreshAll();
  };

  const handleTaskUpdate = async (
    taskId: number,
    patch: Partial<{ status: TaskStatus; assignee_id: number | null }>,
  ) => {
    await api.updateTask(taskId, patch);
    await refreshAll();
  };

  const handleDeleteTask = async (taskId: number) => {
    await api.deleteTask(taskId);
    await refreshAll();
  };

  const handleTriggerReport = async () => {
    if (!projectDetail) return;
    setError(null);
    try {
      await api.triggerReport(projectDetail.id, {
        max_attempts: 3,
        simulate_failures: simulateTransientFailure ? 1 : 0,
      });
      setActiveTab('async');
      await loadProjectData(projectDetail.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to enqueue report');
    }
  };

  const handleRetryJob = async (jobId: number) => {
    if (!projectDetail) return;
    await api.retryJob(jobId);
    await loadProjectData(projectDetail.id);
  };

  const progressPct = useMemo(() => {
    if (!projectDetail || projectDetail.story_count === 0) return 0;
    return Math.round((projectDetail.completed_story_count / projectDetail.story_count) * 100);
  }, [projectDetail]);

  return (
    <div className="app-shell">
      {/* Sidebar */}
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-badge">
            <FolderKanban size={18} />
          </div>
          <span>AgileFlow</span>
        </div>

        <div>
          <div className="sidebar-section-title">
            <span>Projects</span>
            <button
              className="btn-ghost"
              title="New Project"
              onClick={() => setShowNewProject(true)}
            >
              <Plus size={16} />
            </button>
          </div>
          <div className="project-list">
            {projects.map((p) => (
              <button
                key={p.id}
                className={`project-item ${p.id === selectedProjectId ? 'active' : ''}`}
                onClick={() => setSelectedProjectId(p.id)}
              >
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {p.name}
                </span>
                <span className="key-pill">{p.key}</span>
              </button>
            ))}
            {projects.length === 0 && !loading && (
              <p className="muted" style={{ color: '#94a3b8', fontSize: '0.82rem' }}>
                No projects yet. Create one to begin.
              </p>
            )}
          </div>
        </div>

        <div style={{ marginTop: 'auto', display: 'flex', flexDirection: 'column', gap: 8 }}>
          <button
            className="btn"
            style={{ background: 'rgba(255,255,255,0.08)', color: '#fff', borderColor: 'rgba(255,255,255,0.14)' }}
            onClick={() => setShowTeamModal(true)}
          >
            <Users size={15} />
            Team ({team.length})
          </button>
          <a
            href="http://127.0.0.1:8000/docs"
            target="_blank"
            rel="noreferrer"
            className="muted"
            style={{ color: '#94a3b8', fontSize: '0.8rem', textAlign: 'center', textDecoration: 'none' }}
          >
            Open API Docs (Swagger) ↗
          </a>
        </div>
      </aside>

      {/* Main Content */}
      <main className="main-area">
        {error && (
          <div className="error-banner">
            <span>{error}</span>
            <button className="btn-ghost" onClick={() => setError(null)}>
              <X size={16} />
            </button>
          </div>
        )}

        {loading && <p className="muted">Loading workspace...</p>}

        {!loading && projectDetail && (
          <>
            {/* Project Header */}
            <header className="topbar">
              <div className="topbar-row">
                <div>
                  <h1 className="project-title">
                    <span className="key-pill" style={{ background: 'var(--primary)', fontSize: '0.78rem' }}>
                      {projectDetail.key}
                    </span>
                    {projectDetail.name}
                  </h1>
                  <p className="muted" style={{ margin: '4px 0 0' }}>
                    {projectDetail.description || 'No description provided.'}
                  </p>
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                  <select
                    className="select-sm"
                    value={projectDetail.status}
                    onChange={(e) => void handleProjectStatusChange(e.target.value as ProjectStatus)}
                  >
                    <option value="active">Active</option>
                    <option value="on_hold">On Hold</option>
                    <option value="completed">Completed</option>
                  </select>

                  <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: '0.8rem' }}>
                    <input
                      type="checkbox"
                      checked={simulateTransientFailure}
                      onChange={(e) => setSimulateTransientFailure(e.target.checked)}
                    />
                    Simulate 1st-attempt failure
                  </label>

                  <button className="btn btn-primary" onClick={() => void handleTriggerReport()}>
                    <FileBarChart2 size={15} />
                    Generate Async Report
                  </button>

                  <button
                    className="btn btn-danger btn-sm"
                    title="Delete Project"
                    onClick={() => void handleDeleteProject(projectDetail.id)}
                  >
                    <Trash2 size={14} />
                  </button>
                </div>
              </div>

              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 16,
                  marginTop: 14,
                  flexWrap: 'wrap',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <div className="progress-bar">
                    <div className="progress-fill" style={{ width: `${progressPct}%` }} />
                  </div>
                  <span className="muted" style={{ fontSize: '0.82rem' }}>
                    {progressPct}% stories done ({projectDetail.completed_story_count}/{projectDetail.story_count})
                  </span>
                </div>
                <span className="muted" style={{ fontSize: '0.82rem' }}>
                  Tasks: {projectDetail.completed_task_count}/{projectDetail.task_count} completed
                </span>
              </div>
            </header>

            {/* View Switcher & Add Story */}
            <div className="toolbar">
              <div className="tabs">
                <button
                  className={`tab-btn ${activeTab === 'hierarchy' ? 'active' : ''}`}
                  onClick={() => setActiveTab('hierarchy')}
                >
                  <Layers size={15} />
                  Hierarchy (Stories &amp; Tasks)
                </button>
                <button
                  className={`tab-btn ${activeTab === 'board' ? 'active' : ''}`}
                  onClick={() => setActiveTab('board')}
                >
                  <LayoutGrid size={15} />
                  Story Board
                </button>
                <button
                  className={`tab-btn ${activeTab === 'async' ? 'active' : ''}`}
                  onClick={() => setActiveTab('async')}
                >
                  <Activity size={15} />
                  Async Jobs &amp; Activity ({jobs.length})
                </button>
              </div>

              <button className="btn btn-primary" onClick={() => setShowNewStory(true)}>
                <Plus size={15} />
                New User Story
              </button>
            </div>

            {/* Hierarchy View */}
            {activeTab === 'hierarchy' && (
              <div className="story-list">
                {projectDetail.stories.map((story) => {
                  const isOpen = !!expandedStories[story.id];
                  const doneTasks = story.tasks.filter((t) => t.status === 'done').length;
                  const draft = taskDrafts[story.id] ?? { title: '', hours: '2' };

                  return (
                    <div key={story.id} className="story-card">
                      <div className="story-header">
                        <div className="story-left">
                          <button
                            className="btn-ghost"
                            onClick={() =>
                              setExpandedStories((prev) => ({ ...prev, [story.id]: !isOpen }))
                            }
                          >
                            {isOpen ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
                          </button>
                          <div>
                            <div className="story-title">{story.title}</div>
                            {story.description && (
                              <div className="muted" style={{ fontSize: '0.82rem' }}>
                                {story.description}
                              </div>
                            )}
                          </div>
                        </div>

                        <div className="story-meta">
                          <span className={`badge badge-priority-${story.priority}`}>{story.priority}</span>
                          <span className="badge" style={{ background: '#f1f5f9' }}>
                            {story.story_points} pts
                          </span>
                          <span className="muted" style={{ fontSize: '0.8rem' }}>
                            {doneTasks}/{story.tasks.length} tasks
                          </span>

                          <select
                            className="select-sm"
                            value={story.assignee_id ?? ''}
                            onChange={(e) =>
                              void handleStoryUpdate(story.id, {
                                assignee_id: e.target.value ? Number(e.target.value) : null,
                              })
                            }
                          >
                            <option value="">Unassigned</option>
                            {team.map((m) => (
                              <option key={m.id} value={m.id}>
                                {m.name}
                              </option>
                            ))}
                          </select>

                          <select
                            className="select-sm"
                            value={story.status}
                            onChange={(e) =>
                              void handleStoryUpdate(story.id, {
                                status: e.target.value as StoryStatus,
                              })
                            }
                          >
                            {STORY_STATUSES.map((s) => (
                              <option key={s.value} value={s.value}>
                                {s.label}
                              </option>
                            ))}
                          </select>

                          <button
                            className="btn-ghost"
                            title="Delete Story"
                            onClick={() => void handleDeleteStory(story.id)}
                          >
                            <Trash2 size={14} color="#dc2626" />
                          </button>
                        </div>
                      </div>

                      {isOpen && (
                        <div className="task-container">
                          {story.tasks.map((task) => (
                            <div key={task.id} className="task-row">
                              <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                                <CheckCircle2
                                  size={16}
                                  color={task.status === 'done' ? '#16a34a' : '#cbd5e1'}
                                />
                                <span
                                  style={{
                                    textDecoration: task.status === 'done' ? 'line-through' : 'none',
                                    color: task.status === 'done' ? 'var(--text-muted)' : 'var(--text)',
                                    fontSize: '0.9rem',
                                  }}
                                >
                                  {task.title}
                                </span>
                                <span className="muted" style={{ fontSize: '0.78rem' }}>
                                  <Clock size={12} style={{ verticalAlign: 'middle', marginRight: 3 }} />
                                  {task.estimated_hours}h
                                </span>
                              </div>

                              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                                <select
                                  className="select-sm"
                                  value={task.assignee_id ?? ''}
                                  onChange={(e) =>
                                    void handleTaskUpdate(task.id, {
                                      assignee_id: e.target.value ? Number(e.target.value) : null,
                                    })
                                  }
                                >
                                  <option value="">Unassigned</option>
                                  {team.map((m) => (
                                    <option key={m.id} value={m.id}>
                                      {m.name}
                                    </option>
                                  ))}
                                </select>

                                <select
                                  className="select-sm"
                                  value={task.status}
                                  onChange={(e) =>
                                    void handleTaskUpdate(task.id, {
                                      status: e.target.value as TaskStatus,
                                    })
                                  }
                                >
                                  {TASK_STATUSES.map((ts) => (
                                    <option key={ts.value} value={ts.value}>
                                      {ts.label}
                                    </option>
                                  ))}
                                </select>

                                <button
                                  className="btn-ghost"
                                  title="Delete Task"
                                  onClick={() => void handleDeleteTask(task.id)}
                                >
                                  <Trash2 size={14} color="#dc2626" />
                                </button>
                              </div>
                            </div>
                          ))}

                          <form
                            className="inline-form"
                            onSubmit={(e) => void handleCreateTask(e, story.id)}
                          >
                            <input
                              className="input input-sm"
                              style={{ flex: 1, minWidth: 180 }}
                              placeholder="Add a task under this story..."
                              value={draft.title}
                              onChange={(e) =>
                                setTaskDrafts((prev) => ({
                                  ...prev,
                                  [story.id]: { ...draft, title: e.target.value },
                                }))
                              }
                            />
                            <input
                              className="input input-sm"
                              type="number"
                              min="0"
                              step="0.5"
                              style={{ width: 76 }}
                              title="Estimated hours"
                              value={draft.hours}
                              onChange={(e) =>
                                setTaskDrafts((prev) => ({
                                  ...prev,
                                  [story.id]: { ...draft, hours: e.target.value },
                                }))
                              }
                            />
                            <button type="submit" className="btn btn-sm">
                              <Plus size={14} /> Add Task
                            </button>
                          </form>
                        </div>
                      )}
                    </div>
                  );
                })}

                {projectDetail.stories.length === 0 && (
                  <div className="card" style={{ textAlign: 'center', padding: 36 }}>
                    <p className="muted">No user stories in this project yet.</p>
                    <button className="btn btn-primary" onClick={() => setShowNewStory(true)}>
                      <Plus size={15} /> Create First User Story
                    </button>
                  </div>
                )}
              </div>
            )}

            {/* Kanban Board View */}
            {activeTab === 'board' && (
              <div className="board-grid">
                {STORY_STATUSES.map((col) => {
                  const colStories = projectDetail.stories.filter((s) => s.status === col.value);
                  return (
                    <div key={col.value} className="board-col">
                      <div className="board-col-header">
                        <span>{col.label}</span>
                        <span className="badge" style={{ background: '#e2e8f0' }}>
                          {colStories.length}
                        </span>
                      </div>
                      {colStories.map((story) => {
                        const doneCount = story.tasks.filter((t) => t.status === 'done').length;
                        return (
                          <div key={story.id} className="board-card">
                            <div style={{ fontWeight: 600, fontSize: '0.9rem', marginBottom: 6 }}>
                              {story.title}
                            </div>
                            <div
                              style={{
                                display: 'flex',
                                alignItems: 'center',
                                justifyContent: 'space-between',
                                gap: 6,
                                marginBottom: 8,
                              }}
                            >
                              <span className={`badge badge-priority-${story.priority}`}>
                                {story.priority}
                              </span>
                              <span className="muted" style={{ fontSize: '0.78rem' }}>
                                {story.story_points} pts · {doneCount}/{story.tasks.length} tasks
                              </span>
                            </div>
                            <select
                              className="select-sm"
                              style={{ width: '100%' }}
                              value={story.status}
                              onChange={(e) =>
                                void handleStoryUpdate(story.id, {
                                  status: e.target.value as StoryStatus,
                                })
                              }
                            >
                              {STORY_STATUSES.map((opt) => (
                                <option key={opt.value} value={opt.value}>
                                  {opt.label}
                                </option>
                              ))}
                            </select>
                          </div>
                        );
                      })}
                    </div>
                  );
                })}
              </div>
            )}

            {/* Async Jobs & Activity View */}
            {activeTab === 'async' && (
              <div className="panel-grid">
                <div className="card">
                  <h3 style={{ marginTop: 0 }}>Background Report Jobs</h3>
                  <p className="muted" style={{ fontSize: '0.84rem' }}>
                    Jobs run asynchronously in a worker queue with exponential backoff retries (up to 3 attempts).
                  </p>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                    {jobs.map((job) => (
                      <div
                        key={job.id}
                        style={{
                          border: '1px solid var(--border)',
                          borderRadius: 8,
                          padding: 12,
                          display: 'flex',
                          flexDirection: 'column',
                          gap: 6,
                        }}
                      >
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                          <strong>Job #{job.id} · Progress Report</strong>
                          <span className={`badge badge-status-${job.status}`}>{job.status}</span>
                        </div>
                        <div className="muted" style={{ fontSize: '0.8rem' }}>
                          Attempts: {job.attempts}/{job.max_attempts} · Created:{' '}
                          {new Date(job.created_at).toLocaleTimeString()}
                        </div>
                        {job.last_error && (
                          <div style={{ color: 'var(--danger)', fontSize: '0.8rem' }}>
                            {job.last_error}
                          </div>
                        )}
                        <div style={{ display: 'flex', gap: 8 }}>
                          {job.result && (
                            <button
                              className="btn btn-sm btn-primary"
                              onClick={() => setActiveReport(job.result)}
                            >
                              View Report
                            </button>
                          )}
                          {job.status === 'failed' && (
                            <button
                              className="btn btn-sm"
                              onClick={() => void handleRetryJob(job.id)}
                            >
                              <RefreshCw size={13} /> Retry Job
                            </button>
                          )}
                        </div>
                      </div>
                    ))}
                    {jobs.length === 0 && <p className="muted">No background jobs yet.</p>}
                  </div>
                </div>

                <div className="card">
                  <h3 style={{ marginTop: 0 }}>Recent Project Activity</h3>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                    {activity.map((ev) => (
                      <div
                        key={ev.id}
                        style={{
                          borderBottom: '1px solid var(--border)',
                          paddingBottom: 8,
                          fontSize: '0.86rem',
                        }}
                      >
                        <div>
                          <strong style={{ textTransform: 'capitalize' }}>
                            {ev.entity_type} {ev.action}
                          </strong>{' '}
                          — {ev.details}
                        </div>
                        <div className="muted" style={{ fontSize: '0.76rem' }}>
                          {new Date(ev.created_at).toLocaleString()}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </>
        )}
      </main>

      {/* New Project Modal */}
      {showNewProject && (
        <NewProjectModal
          onClose={() => setShowNewProject(false)}
          onCreated={async (proj) => {
            setShowNewProject(false);
            await loadBootstrap();
            setSelectedProjectId(proj.id);
          }}
        />
      )}

      {/* New Story Modal */}
      {showNewStory && projectDetail && (
        <NewStoryModal
          projectId={projectDetail.id}
          team={team}
          onClose={() => setShowNewStory(false)}
          onCreated={async () => {
            setShowNewStory(false);
            await refreshAll();
          }}
        />
      )}

      {/* Team Modal */}
      {showTeamModal && (
        <TeamModal
          team={team}
          onClose={() => setShowTeamModal(false)}
          onUpdated={async () => {
            const updated = await api.listTeam();
            setTeam(updated);
          }}
        />
      )}

      {/* Report Modal */}
      {activeReport && (
        <div className="modal-backdrop" onClick={() => setActiveReport(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <h3 style={{ margin: 0 }}>
                {activeReport.project_key} — Progress Report
              </h3>
              <button className="btn-ghost" onClick={() => setActiveReport(null)}>
                <X size={18} />
              </button>
            </div>
            <p className="muted" style={{ fontSize: '0.82rem' }}>
              Generated at {new Date(activeReport.generated_at).toLocaleString()}
            </p>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10, marginBottom: 14 }}>
              <div className="card">
                <div className="muted" style={{ fontSize: '0.78rem' }}>Story Points</div>
                <strong style={{ fontSize: '1.2rem' }}>
                  {activeReport.story_points_completed} / {activeReport.story_points_total} ({activeReport.points_completion_pct}%)
                </strong>
              </div>
              <div className="card">
                <div className="muted" style={{ fontSize: '0.78rem' }}>Tasks Completed</div>
                <strong style={{ fontSize: '1.2rem' }}>
                  {activeReport.tasks_done} / {activeReport.tasks_total}
                </strong>
              </div>
            </div>
            <h4 style={{ marginBottom: 6 }}>Workload by Team Member</h4>
            {Object.entries(activeReport.workload_by_member).map(([name, stats]) => (
              <div
                key={name}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  padding: '6px 0',
                  borderBottom: '1px solid var(--border)',
                  fontSize: '0.88rem',
                }}
              >
                <span>{name}</span>
                <span>
                  {stats.done}/{stats.tasks} tasks · {stats.hours}h est.
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function NewProjectModal({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated: (p: ProjectSummary) => Promise<void>;
}) {
  const [key, setKey] = useState('');
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [err, setErr] = useState<string | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setErr(null);
    try {
      const created = await api.createProject({ key, name, description });
      await onCreated(created);
    } catch (error) {
      setErr(error instanceof Error ? error.message : 'Failed to create project');
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h3 style={{ marginTop: 0 }}>New Project</h3>
        {err && <div className="error-banner">{err}</div>}
        <form className="form-grid" onSubmit={(e) => void submit(e)}>
          <div className="field">
            <label>Project Key (e.g. WEB)</label>
            <input
              className="input"
              required
              maxLength={10}
              value={key}
              onChange={(e) => setKey(e.target.value.toUpperCase())}
            />
          </div>
          <div className="field">
            <label>Project Name</label>
            <input className="input" required value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <div className="field">
            <label>Description</label>
            <textarea
              className="input"
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </div>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
            <button type="button" className="btn" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary">
              Create Project
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

function NewStoryModal({
  projectId,
  team,
  onClose,
  onCreated,
}: {
  projectId: number;
  team: TeamMember[];
  onClose: () => void;
  onCreated: () => Promise<void>;
}) {
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [priority, setPriority] = useState<Priority>('medium');
  const [points, setPoints] = useState(3);
  const [assigneeId, setAssigneeId] = useState<string>('');
  const [err, setErr] = useState<string | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setErr(null);
    try {
      await api.createStory(projectId, {
        title,
        description,
        priority,
        story_points: points,
        assignee_id: assigneeId ? Number(assigneeId) : null,
      });
      await onCreated();
    } catch (error) {
      setErr(error instanceof Error ? error.message : 'Failed to create story');
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h3 style={{ marginTop: 0 }}>New User Story</h3>
        {err && <div className="error-banner">{err}</div>}
        <form className="form-grid" onSubmit={(e) => void submit(e)}>
          <div className="field">
            <label>Title</label>
            <input className="input" required value={title} onChange={(e) => setTitle(e.target.value)} />
          </div>
          <div className="field">
            <label>Description</label>
            <textarea
              className="input"
              rows={2}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 10 }}>
            <div className="field">
              <label>Priority</label>
              <select
                className="input"
                value={priority}
                onChange={(e) => setPriority(e.target.value as Priority)}
              >
                {PRIORITIES.map((p) => (
                  <option key={p} value={p}>
                    {p}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label>Story Points</label>
              <input
                className="input"
                type="number"
                min={0}
                max={100}
                value={points}
                onChange={(e) => setPoints(Number(e.target.value))}
              />
            </div>
            <div className="field">
              <label>Assignee</label>
              <select
                className="input"
                value={assigneeId}
                onChange={(e) => setAssigneeId(e.target.value)}
              >
                <option value="">Unassigned</option>
                {team.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
            <button type="button" className="btn" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary">
              Create Story
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

function TeamModal({
  team,
  onClose,
  onUpdated,
}: {
  team: TeamMember[];
  onClose: () => void;
  onUpdated: () => Promise<void>;
}) {
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<TeamRole>('developer');
  const [err, setErr] = useState<string | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setErr(null);
    try {
      await api.createTeamMember({ name, email, role });
      setName('');
      setEmail('');
      await onUpdated();
    } catch (error) {
      setErr(error instanceof Error ? error.message : 'Failed to add member');
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <h3 style={{ margin: 0 }}>Team Members</h3>
          <button className="btn-ghost" onClick={onClose}>
            <X size={18} />
          </button>
        </div>
        <div style={{ margin: '12px 0', display: 'flex', flexDirection: 'column', gap: 8 }}>
          {team.map((m) => (
            <div
              key={m.id}
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                padding: '6px 10px',
                background: 'var(--surface-muted)',
                borderRadius: 6,
                fontSize: '0.88rem',
              }}
            >
              <span>
                <strong>{m.name}</strong> ({m.email})
              </span>
              <span className="badge" style={{ background: '#e2e8f0' }}>
                {m.role}
              </span>
            </div>
          ))}
        </div>
        {err && <div className="error-banner">{err}</div>}
        <form className="form-grid" onSubmit={(e) => void submit(e)}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
            <input
              className="input"
              placeholder="Full name"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
            <input
              className="input"
              type="email"
              placeholder="Email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            <select
              className="input"
              value={role}
              onChange={(e) => setRole(e.target.value as TeamRole)}
            >
              <option value="developer">Developer</option>
              <option value="pm">PM</option>
              <option value="designer">Designer</option>
              <option value="qa">QA</option>
              <option value="admin">Admin</option>
            </select>
            <button type="submit" className="btn btn-primary">
              Add Member
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
