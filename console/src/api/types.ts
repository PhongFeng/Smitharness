export type LifecyclePhase =
  | 'concept'
  | 'prototype'
  | 'vertical_slice'
  | 'production'
  | 'polish'
  | 'live';

export type EngineID = 'godot' | 'smitharness' | 'unreal';

export type AgentID = 'codex' | 'qoder-cn' | 'antigravity' | 'claude-code';

export type Discipline =
  | 'product'
  | 'tech'
  | 'blender_3d'
  | 'audio'
  | 'ui'
  | 'engine_dev'
  | 'godot_dev'
  | 'qa';

export type TaskKind = 'bootstrap' | 'plan' | 'execute' | 'verify' | 'reflect';

export interface AgentQuota {
  label?: string;
  remaining: number;
  unit: string;
  window_minutes?: number;
  resets_at?: number;
}

export interface AgentStatus {
  installed: boolean;
  account?: string;
  version?: string;
  quotas?: AgentQuota[];
}

export interface EngineCapability {
  available: boolean;
  version?: string;
  platforms?: string[];
  mcp_ready?: boolean;
}

export interface NodeCapabilities {
  os?: string;
  arch?: string;
  agent_version?: string;
  brain_provider?: string;
  godot_version?: string;
  engines?: Record<string, EngineCapability>;
  blender_version?: string;
  chrome_ready?: boolean;
  github_ready?: boolean;
  media_engines?: Record<string, boolean>;
  agents?: Record<string, AgentStatus>;
}

export interface ComputeNode {
  id: string;
  name: string;
  online: boolean;
  last_seen_at?: string;
  capabilities: NodeCapabilities;
  created_at: string;
}

export interface Project {
  id: string;
  slug: string;
  name: string;
  description: string;
  engine?: EngineID;
  engine_config?: { space?: '2d' | '3d' | '2.5d'; [k: string]: unknown };
  target_platforms?: string[];
  repo_url: string;
  repo_visibility?: 'public' | 'private';
  default_branch: string;
  phase: LifecyclePhase;
  main_sha?: string;
  auto_create_repo: boolean;
  bootstrapped: boolean;
  memory_md?: string;
  docs_snapshot?: Record<string, string>;
  created_at: string;
  updated_at: string;
}

export interface PlannedTaskSpec {
  key: string;
  title: string;
  kind: TaskKind;
  discipline: Discipline;
  agent: AgentID;
  required_platform?: string;
  instructions: string;
  acceptance_criteria: string[];
  depends_on: string[];
}

export interface Milestone {
  id: string;
  project_id: string;
  title: string;
  phase: LifecyclePhase;
  goal: string;
  status: string;
  plan_draft?: {
    summary?: string;
    tasks?: PlannedTaskSpec[];
  };
  planner_agent: AgentID;
  created_at: string;
  updated_at: string;
}

export interface Task {
  id: string;
  project_id: string;
  milestone_id?: string;
  sequence: number;
  title: string;
  kind: TaskKind;
  discipline: Discipline;
  agent: AgentID;
  required_platform?: string;
  instructions: string;
  acceptance_criteria: string[];
  depends_on: string[];
  status: string;
  base_sha?: string;
  commit_sha?: string;
  merged_sha?: string;
  attempt_count: number;
  max_attempts: number;
  error_summary?: string;
  created_at: string;
  updated_at: string;
}

export interface Run {
  id: string;
  task_id: string;
  node_id: string;
  attempt: number;
  status: string;
  started_at: string;
  finished_at?: string;
  duration_ms: number;
  exit_code: number;
  summary?: string;
}

export interface RunEvent {
  id: number;
  run_id: string;
  kind: string;
  message: string;
  created_at: string;
}

export interface BuildPreview {
  artifact_id: string;
  kind: 'screenshot' | 'preview_3d' | 'audio' | string;
  label: string;
}

export interface AestheticReview {
  enabled: boolean;
  skipped_reason?: string;
  overall_score: number;
  passed: boolean;
  dimensions?: Record<string, { score: number; max: number; notes?: string }>;
  defects?: Array<{ discipline?: string; severity?: string; asset?: string; issue: string; fix?: string }>;
  summary?: string;
}

export interface BuildDeliverable {
  platform: string;
  kind?: string;
  label?: string;
  url?: string;
  artifact_id?: string;
  size_mb?: number;
  sha256?: string;
}

export interface Build {
  id: string;
  project_id: string;
  milestone_id?: string;
  run_id?: string;
  git_sha: string;
  web_artifact_id?: string;
  deliverables?: BuildDeliverable[];
  scorecard: {
    engine?: EngineID;
    overall_score?: number;
    passed?: boolean;
    dimensions?: Record<string, { score: number; max: number; detail?: unknown; count?: number; passed_count?: number }>;
    aesthetic_review?: AestheticReview;
  };
  previews?: BuildPreview[];
  overall_score: number;
  passed: boolean;
  producer_rating?: number;
  producer_notes?: string;
  created_at: string;
}

export interface PlayTicket {
  token: string;
  build_id: string;
  url: string;
  expires_at: string;
}

export interface DeliverableDownloadURL {
  url: string;
  filename: string;
  platform: string;
  size_bytes: number;
  sha256: string;
  expires_at: string;
}

export interface Lesson {
  id: string;
  project_id: string;
  discipline: Discipline;
  agent: AgentID;
  symptom: string;
  root_cause: string;
  resolution: string;
  check_rule?: string;
  created_at: string;
}

export interface EvolutionProposal {
  id: string;
  project_id?: string;
  skill_name: string;
  from_version: number;
  to_version: number;
  rationale: string;
  diff_patch: string;
  eval_summary?: Record<string, unknown>;
  status: 'pending' | 'approved' | 'rejected' | 'rolled_back';
  created_at: string;
  updated_at: string;
}

export interface BenchmarkRow {
  discipline: Discipline;
  agent: AgentID;
  total_runs: number;
  succeeded_runs: number;
  pass_rate: number;
  avg_duration_ms: number;
}
