import type {
  AgentID,
  BenchmarkRow,
  Build,
  ComputeNode,
  DeliverableDownloadURL,
  EngineID,
  EvolutionProposal,
  Lesson,
  LifecyclePhase,
  Milestone,
  PlannedTaskSpec,
  PlayTicket,
  Project,
  Run,
  RunEvent,
  Task,
} from './types';

const TOKEN_KEY = 'smitharness_operator_token';

export function getStoredToken(): string {
  return localStorage.getItem(TOKEN_KEY) || '';
}

export function setStoredToken(token: string): void {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token.trim());
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

async function req<T>(path: string, init?: RequestInit, auth = true): Promise<T> {
  const headers = new Headers(init?.headers);
  if (init?.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  if (auth) {
    const tok = getStoredToken();
    if (tok) headers.set('Authorization', `Bearer ${tok}`);
  }
  const resp = await fetch(path, { ...init, headers });
  if (!resp.ok) {
    const text = await resp.text();
    let msg = `${resp.status} ${resp.statusText}`;
    try {
      const parsed = JSON.parse(text);
      if (parsed.error) msg = parsed.error;
    } catch {
      if (text) msg = text.slice(0, 200);
    }
    throw new Error(msg);
  }
  if (resp.status === 204) return undefined as T;
  return resp.json() as Promise<T>;
}

export const api = {
  checkAuth: (token: string) =>
    req<{ authenticated: boolean }>(
      '/api/v1/auth/check',
      { headers: { Authorization: `Bearer ${token.trim()}` } },
      false,
    ),

  listNodes: () => req<{ nodes: ComputeNode[] }>('/api/v1/nodes').then((r) => r.nodes),
  registerNode: (name: string) =>
    req<{ node: ComputeNode; token: string }>('/api/v1/nodes', {
      method: 'POST',
      body: JSON.stringify({ name }),
    }),

  listProjects: () => req<{ projects: Project[] }>('/api/v1/projects').then((r) => r.projects),
  createProject: (body: {
    slug: string;
    name: string;
    description: string;
    engine?: EngineID;
    engine_config?: Record<string, unknown>;
    target_platforms?: string[];
    repo_url: string;
    repo_visibility?: 'public' | 'private';
    auto_create_repo: boolean;
  }) =>
    req<{ project: Project; bootstrap_task: Task }>('/api/v1/projects', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  listMilestones: (projectId: string) =>
    req<{ milestones: Milestone[] }>(`/api/v1/projects/${encodeURIComponent(projectId)}/milestones`).then(
      (r) => r.milestones,
    ),
  createMilestone: (
    projectId: string,
    body: { title: string; phase: LifecyclePhase; goal: string; planner_agent: AgentID },
  ) =>
    req<{ milestone: Milestone; plan_task: Task }>(
      `/api/v1/projects/${encodeURIComponent(projectId)}/milestones`,
      { method: 'POST', body: JSON.stringify(body) },
    ),
  approveMilestone: (milestoneId: string, tasks: PlannedTaskSpec[]) =>
    req<{ tasks: Task[] }>(`/api/v1/milestones/${encodeURIComponent(milestoneId)}/approve`, {
      method: 'POST',
      body: JSON.stringify({ tasks }),
    }),

  listTasks: (projectId: string, milestoneId = '') => {
    const q = milestoneId ? `?milestone_id=${encodeURIComponent(milestoneId)}` : '';
    return req<{ tasks: Task[] }>(`/api/v1/projects/${encodeURIComponent(projectId)}/tasks${q}`).then(
      (r) => r.tasks,
    );
  },
  retryTask: (taskId: string) =>
    req<Task>(`/api/v1/tasks/${encodeURIComponent(taskId)}/retry`, { method: 'POST' }),
  listTaskRuns: (taskId: string) =>
    req<{ runs: Run[] }>(`/api/v1/tasks/${encodeURIComponent(taskId)}/runs`).then((r) => r.runs),
  listRunEvents: (runId: string) =>
    req<{ events: RunEvent[] }>(`/api/v1/runs/${encodeURIComponent(runId)}/events`).then((r) => r.events),

  listBuilds: (projectId = '') => {
    const q = projectId ? `?project_id=${encodeURIComponent(projectId)}` : '';
    return req<{ builds: Build[] }>(`/api/v1/builds${q}`).then((r) => r.builds);
  },
  triggerVerify: (projectId: string, milestoneId = '', targetPlatform = '') =>
    req<{ task: Task }>(`/api/v1/projects/${encodeURIComponent(projectId)}/verify`, {
      method: 'POST',
      body: JSON.stringify({
        milestone_id: milestoneId,
        ...(targetPlatform ? { target_platform: targetPlatform } : {}),
      }),
    }),
  issuePlayTicket: (buildId: string) =>
    req<PlayTicket>(`/api/v1/builds/${encodeURIComponent(buildId)}/play-ticket`, { method: 'POST' }),
  issueDeliverableDownloadUrl: (buildId: string, index: number) =>
    req<DeliverableDownloadURL>(
      `/api/v1/builds/${encodeURIComponent(buildId)}/deliverables/${index}/download-url`,
      { method: 'POST' },
    ),
  submitFeedback: (
    buildId: string,
    body: { rating: number; notes: string; complete_milestone: boolean; trigger_reflect: boolean },
  ) =>
    req<{ status: string; reflect_task?: Task }>(
      `/api/v1/builds/${encodeURIComponent(buildId)}/feedback`,
      { method: 'POST', body: JSON.stringify(body) },
    ),

  listLessons: (projectId = '') => {
    const q = projectId ? `?project_id=${encodeURIComponent(projectId)}` : '';
    return req<{ lessons: Lesson[] }>(`/api/v1/evolution/lessons${q}`).then((r) => r.lessons);
  },
  listProposals: (projectId = '') => {
    const q = projectId ? `?project_id=${encodeURIComponent(projectId)}` : '';
    return req<{ proposals: EvolutionProposal[] }>(`/api/v1/evolution/proposals${q}`).then(
      (r) => r.proposals,
    );
  },
  decideProposal: (id: string, status: 'approved' | 'rejected' | 'rolled_back') =>
    req<EvolutionProposal>(`/api/v1/evolution/proposals/${encodeURIComponent(id)}/decision`, {
      method: 'POST',
      body: JSON.stringify({ status }),
    }),
  benchmarks: () => req<{ benchmarks: BenchmarkRow[] }>('/api/v1/evolution/benchmarks').then((r) => r.benchmarks),

  artifactContentUrl: (artifactId: string) =>
    `/api/v1/artifacts/${encodeURIComponent(artifactId)}/content?token=${encodeURIComponent(getStoredToken())}`,
  runStreamUrl: (runId: string) =>
    `/api/v1/runs/${encodeURIComponent(runId)}/stream?token=${encodeURIComponent(getStoredToken())}`,
};
