# Smitharness 领域与核心模块类图（Mermaid Class Diagrams）

> 本文档严格依据生产代码（`server/internal/domain/models.go`、`agent/smitharness/`）绘制，用于研发评审、二次扩展与新接入 Agent/引擎时的接口对齐。

---

## 1. Go 控制面核心领域模型类图（`server/internal/domain`）

```mermaid
classDiagram
    direction LR

    class Node {
        +string ID
        +string Name
        +bool Online
        +Time LastSeenAt
        +NodeCapabilities Capabilities
        +Time CreatedAt
    }

    class NodeCapabilities {
        +string OS
        +string Arch
        +string AgentVersion
        +string BrainProvider
        +string GodotVersion
        +string BlenderVersion
        +bool ChromeReady
        +bool GitHubReady
        +Map~string,bool~ MediaEngines
        +Map~string,AgentStatus~ Agents
    }

    class AgentStatus {
        +bool Installed
        +string Account
        +string Version
        +List~AgentQuota~ Quotas
    }

    class AgentQuota {
        +string Label
        +float64 Remaining
        +string Unit
        +int WindowMinutes
        +int64 ResetsAt
    }

    class Project {
        +string ID
        +string Slug
        +string Name
        +string Description
        +string RepoURL
        +string RepoVisibility
        +string DefaultBranch
        +LifecyclePhase Phase
        +string MainSHA
        +bool AutoCreateRepo
        +bool Bootstrapped
        +string MemoryMD
        +RawMessage DocsSnapshot
    }

    class Milestone {
        +string ID
        +string ProjectID
        +string Title
        +LifecyclePhase Phase
        +string Goal
        +RawMessage References
        +MilestoneStatus Status
        +RawMessage PlanDraft
        +AgentID PlannerAgent
    }

    class Task {
        +string ID
        +string ProjectID
        +string MilestoneID
        +int Sequence
        +string Title
        +TaskKind Kind
        +Discipline Discipline
        +AgentID Agent
        +string Instructions
        +List~string~ AcceptanceCriteria
        +List~string~ DependsOn
        +TaskStatus Status
        +string BaseSHA
        +string CommitSHA
        +string MergedSHA
        +int AttemptCount
        +int MaxAttempts
        +string ErrorSummary
        +RawMessage Payload
    }

    class Run {
        +string ID
        +string TaskID
        +string NodeID
        +int Attempt
        +RunStatus Status
        +Time LeaseUntil
        +Time StartedAt
        +Time FinishedAt
        +int64 DurationMs
        +int ExitCode
        +string Summary
        +RawMessage Metrics
        +RawMessage OutputJSON
    }

    class RunEvent {
        +int64 ID
        +string RunID
        +string Kind
        +string Message
        +RawMessage Data
        +Time CreatedAt
    }

    class Build {
        +string ID
        +string ProjectID
        +string MilestoneID
        +string RunID
        +string GitSHA
        +string WebArtifactID
        +RawMessage Scorecard
        +RawMessage Previews
        +float64 OverallScore
        +bool Passed
        +int ProducerRating
        +string ProducerNotes
    }

    class Artifact {
        +string ID
        +string ProjectID
        +string RunID
        +string BuildID
        +string Kind
        +string Filename
        +string MediaType
        +int64 SizeBytes
        +string SHA256
        +string RelPath
    }

    class PlayTicket {
        +string Token
        +string BuildID
        +string URL
        +Time ExpiresAt
    }

    class Lesson {
        +string ID
        +string ProjectID
        +Discipline Discipline
        +AgentID Agent
        +string Symptom
        +string RootCause
        +string Resolution
        +string CheckRule
    }

    class EvolutionProposal {
        +string ID
        +string ProjectID
        +string SkillName
        +int FromVersion
        +int ToVersion
        +string Rationale
        +string DiffPatch
        +RawMessage EvalSummary
        +ProposalStatus Status
    }

    Node *-- NodeCapabilities : embeds
    NodeCapabilities *-- AgentStatus : maps
    AgentStatus *-- AgentQuota : contains

    Project "1" o-- "*" Milestone : owns
    Project "1" o-- "*" Task : owns
    Project "1" o-- "*" Build : produces
    Project "1" o-- "*" Artifact : stores
    Project "1" o-- "*" Lesson : accumulates
    Project "1" o-- "*" EvolutionProposal : evolves

    Milestone "1" o-- "*" Task : schedules DAG
    Milestone "1" o-- "*" Build : verifies

    Task "1" *-- "*" Run : executes attempts
    Node "1" -- "*" Run : claims with lease
    Run "1" *-- "*" RunEvent : streams trace
    Run "1" -- "*" Artifact : uploads
    Build "1" --> "0..1" Artifact : web_artifact_id
    Build "1" o-- "*" PlayTicket : grants access
```

---

## 2. Python Agent 内核、Brain 与一级子 Agent 适配类图（`agent/smitharness/`）

```mermaid
classDiagram
    direction TB

    class SmitharnessAgent {
        +AgentConfig cfg
        +ControlPlaneClient client
        +dict~str,SubagentAdapter~ adapters
        +Brain brain
        +MergeQueue merge_queue
        +SkillManager skills
        +probe_capabilities() dict
        +ping_agents(timeout_sec) dict
        +run_forever() None
        +execute_job(job) dict
        -_handle_bootstrap(project, emit) dict
        -_handle_plan(repo_dir, project, milestone, task, emit) dict
        -_handle_execute(repo_dir, project, task, run_id, emit) dict
        -_verify_discipline_gate(wt_dir, project_id, discipline, run_id, emit) tuple
        -_handle_verify(repo_dir, project, task, run_id, emit) dict
        -_handle_reflect(repo_dir, project, task, run_id, emit) dict
    }

    class ControlPlaneClient {
        +str server_url
        +str token
        +heartbeat(capabilities, active_run_id) dict
        +claim() dict
        +emit_event(run_id, kind, message, data) None
        +upload_artifact(run_id, project_id, kind, path, media_type) dict
        +complete_run(run_id, payload) dict
        +list_proposals(status) list
    }

    class Brain {
        <<Protocol>>
        +complete_json(cwd, system_prompt, user_prompt, preferred_agent, emit) dict
    }

    class CLIBrain {
        +dict~str,SubagentAdapter~ adapters
        +str default_agent
        +complete_json(cwd, system_prompt, user_prompt, preferred_agent, emit) dict
    }

    class OpenAICompatibleBrain {
        +BrainConfig cfg
        +complete_json(cwd, system_prompt, user_prompt, preferred_agent, emit) dict
    }

    class SubagentAdapter {
        <<Protocol>>
        +str agent_id
        +str display_name
        +probe() AgentStatus
        +run(cwd, prompt, read_only, timeout_sec, emit) AgentRunResult
    }

    class CodexAdapter {
        +str agent_id
        +str command
        +probe() AgentStatus
        +run(cwd, prompt, read_only, timeout_sec, emit) AgentRunResult
    }

    class QoderCNAdapter {
        +str agent_id
        +str command
        +str model
        -_resolve_model(exe) str
        +probe() AgentStatus
        +run(cwd, prompt, read_only, timeout_sec, emit) AgentRunResult
    }

    class AntigravityAdapter {
        +str agent_id
        +str command
        +probe() AgentStatus
        +run(cwd, prompt, read_only, timeout_sec, emit) AgentRunResult
    }

    class ClaudeCodeAdapter {
        +str agent_id
        +str command
        -_blender_mcp_config() str
        +probe() AgentStatus
        +run(cwd, prompt, read_only, timeout_sec, emit) AgentRunResult
    }

    class MergeQueue {
        +Path worktrees_root
        +create_worktree(repo_dir, slug, run_id, default_branch) tuple
        +commit_and_merge(repo_dir, wt_dir, slug, run_id, commit_message, default_branch) MergeResult
        +save_wip_branch(repo_dir, wt_dir, slug, task_id, run_id) str
        +cleanup_worktree(repo_dir, wt_dir, slug, run_id) None
    }

    class SkillManager {
        +Path builtin_skills_dir
        +Path knowledge_dir
        +current_text(skill_name, repo_dir) tuple
        +apply_project_skill_update(repo_dir, skill_name, new_version, appended_guidance, proposal_id) Path
        +rollback_project_skill(repo_dir, skill_name, target_version) bool
        +evaluate_proposal_smoke(skill_name, diff_patch) dict
    }

    SmitharnessAgent --> ControlPlaneClient : HTTP sync
    SmitharnessAgent --> Brain : Plan & Reflect & Critic
    SmitharnessAgent --> MergeQueue : Git isolation & merge
    SmitharnessAgent --> SkillManager : Skill evolution
    SmitharnessAgent "1" o-- "4" SubagentAdapter : registers

    Brain <|.. CLIBrain : implements
    Brain <|.. OpenAICompatibleBrain : implements
    CLIBrain --> SubagentAdapter : delegates read-only

    SubagentAdapter <|.. CodexAdapter : implements
    SubagentAdapter <|.. QoderCNAdapter : implements
    SubagentAdapter <|.. AntigravityAdapter : implements
    SubagentAdapter <|.. ClaudeCodeAdapter : implements
```

---

## 3. 确定性验证 Harness、Scorecard v2 与本地多模态管线类图

```mermaid
classDiagram
    direction LR

    class BuildScorecard {
        +float overall_score
        +bool passed
        +dict dimensions
        +AestheticReviewResult aesthetic_review
        +to_dict() dict
    }

    class GodotVerifyResult {
        +bool passed
        +bool import_ok
        +bool tests_ok
        +list~str~ errors
        +dict test_details
    }

    class GodotExportResult {
        +bool passed
        +str web_dir
        +str zip_path
        +float bundle_mb
        +int file_count
        +list~str~ errors
    }

    class WebQAResult {
        +bool passed
        +bool canvas_found
        +bool canvas_non_blank
        +list~str~ screenshots
        +list~str~ console_errors
        +list~str~ page_errors
        +list~dict~ step_results
    }

    class GlbCheckResult {
        +str path
        +bool passed
        +int triangles
        +int meshes
        +bool has_uv
        +bool has_pbr_material
        +bool has_skinning
        +list~str~ animations
        +list~float~ bbox_size
        +bool game_synced
        +str preview_png
        +dict~str,str~ animation_sheets
        +list~str~ issues
    }

    class AudioCheckResult {
        +str path
        +bool passed
        +float duration_sec
        +int sample_rate
        +int channels
        +float rms_dbfs
        +float peak_dbfs
        +float dynamic_range_db
        +float spectral_centroid_hz
        +bool game_synced
        +str preview_png
        +list~str~ issues
    }

    class AestheticReviewResult {
        +bool enabled
        +str skipped_reason
        +float overall_score
        +bool passed
        +str summary
        +dict dimensions
        +list~dict~ defects
    }

    class MediaCLI {
        <<smitharness-media>>
        +status() dict
        +audio_music(prompt, bpm, duration, seed, out) dict
        +audio_sfx(prompt, duration, seed, out) dict
        +concept_image(prompt, width, height, out) dict
        +mesh_gen(image, steps, seed, out) dict
        +mesh_optimize(in_path, target_tris, height_m, out) dict
        +motion_search(query) list
        +motion_retarget(rig, bvh, action, out) dict
    }

    class MediaLock {
        <<media_lock.py>>
        +acquire_media_lock(lock_path) ContextManager
        +env_python(env_dir) Path
        +probe_media_engines(cfg) dict
    }

    BuildScorecard *-- GodotVerifyResult : godot_3d (25 pts)
    BuildScorecard *-- GodotExportResult : web_export (20 pts)
    BuildScorecard *-- WebQAResult : webgl_qa (25 pts)
    BuildScorecard *-- GlbCheckResult : blender_pbr (15 pts)
    BuildScorecard *-- AudioCheckResult : audio_dsp (15 pts)
    BuildScorecard o-- AestheticReviewResult : aesthetic_review (4x25 advisory)

    MediaCLI --> MediaLock : serializes heavy MLX/MPS models
    MediaCLI ..> GlbCheckResult : verifies & renders turntables/8-frame sheets
    MediaCLI ..> AudioCheckResult : masters & renders spectrograms
```
