package domain

import (
	"encoding/json"
	"strings"
	"time"
)

// LifecyclePhase represents a real game studio production stage.
type LifecyclePhase string

const (
	PhaseConcept       LifecyclePhase = "concept"
	PhasePrototype     LifecyclePhase = "prototype"
	PhaseVerticalSlice LifecyclePhase = "vertical_slice"
	PhaseProduction    LifecyclePhase = "production"
	PhasePolish        LifecyclePhase = "polish"
	PhaseLive          LifecyclePhase = "live"
)

func ValidLifecyclePhase(p LifecyclePhase) bool {
	switch p {
	case PhaseConcept, PhasePrototype, PhaseVerticalSlice, PhaseProduction, PhasePolish, PhaseLive:
		return true
	default:
		return false
	}
}

// EngineID identifies the supported game engines.
type EngineID string

const (
	EngineGodot       EngineID = "godot"
	EngineSmitharness EngineID = "smitharness"
	EngineUnreal      EngineID = "unreal"
)

func ValidEngineID(e EngineID) bool {
	switch e {
	case EngineGodot, EngineSmitharness, EngineUnreal:
		return true
	default:
		return false
	}
}

func NormalizeEngineID(raw string) EngineID {
	switch EngineID(raw) {
	case EngineGodot, EngineSmitharness, EngineUnreal:
		return EngineID(raw)
	default:
		return EngineGodot
	}
}

func DefaultTargetPlatforms(e EngineID) []string {
	switch e {
	case EngineUnreal:
		return []string{"win64"}
	default:
		return []string{"web"}
	}
}

// TaskKind explicitly classifies the work executed by the Smitharness Agent.
type TaskKind string

const (
	TaskBootstrap TaskKind = "bootstrap" // Initialize game Git repo from engine starter template
	TaskPlan      TaskKind = "plan"      // Observe repo & propose Milestone plan
	TaskExecute   TaskKind = "execute"   // Delegate discipline task to a first-class subagent CLI in worktree
	TaskVerify    TaskKind = "verify"    // Verify project, export build & run full automated Scorecard
	TaskReflect   TaskKind = "reflect"   // Distill lessons, update memory.md, propose skill improvements
)

func ValidTaskKind(k TaskKind) bool {
	switch k {
	case TaskBootstrap, TaskPlan, TaskExecute, TaskVerify, TaskReflect:
		return true
	default:
		return false
	}
}

// Discipline represents game studio craft areas.
type Discipline string

const (
	DisciplineProduct   Discipline = "product"
	DisciplineTech      Discipline = "tech"
	DisciplineBlender3D Discipline = "blender_3d"
	DisciplineAudio     Discipline = "audio"
	DisciplineUI        Discipline = "ui"
	DisciplineEngineDev Discipline = "engine_dev"
	DisciplineGodotDev  Discipline = "godot_dev" // Legacy alias retained for backward compatibility
	DisciplineQA        Discipline = "qa"
)

func ValidDiscipline(d Discipline) bool {
	switch d {
	case DisciplineProduct, DisciplineTech, DisciplineBlender3D, DisciplineAudio, DisciplineUI, DisciplineEngineDev, DisciplineGodotDev, DisciplineQA:
		return true
	default:
		return false
	}
}

// TaskRequiresEngine reports whether a task needs the project's game engine toolchain installed on the node.
func TaskRequiresEngine(kind TaskKind, disc Discipline) bool {
	switch kind {
	case TaskBootstrap, TaskVerify:
		return true
	case TaskExecute:
		switch disc {
		case DisciplineEngineDev, DisciplineGodotDev, DisciplineUI, DisciplineTech, DisciplineQA:
			return true
		default:
			return false
		}
	default:
		return false
	}
}

// AgentID identifies the supported first-class subagent CLIs.
type AgentID string

const (
	AgentCodex       AgentID = "codex"
	AgentQoderCN     AgentID = "qoder-cn"
	AgentAntigravity AgentID = "antigravity"
	AgentClaudeCode  AgentID = "claude-code"
)

func ValidAgentID(a AgentID) bool {
	switch a {
	case AgentCodex, AgentQoderCN, AgentAntigravity, AgentClaudeCode:
		return true
	default:
		return false
	}
}

type MilestoneStatus string

const (
	MilestoneDraft            MilestoneStatus = "draft"
	MilestonePlanning         MilestoneStatus = "planning"
	MilestoneAwaitingApproval MilestoneStatus = "awaiting_approval"
	MilestoneActive           MilestoneStatus = "active"
	MilestoneVerifying        MilestoneStatus = "verifying"
	MilestoneReadyForReview   MilestoneStatus = "ready_for_review"
	MilestoneCompleted        MilestoneStatus = "completed"
	MilestoneArchived         MilestoneStatus = "archived"
)

type TaskStatus string

const (
	TaskPending   TaskStatus = "pending"
	TaskQueued    TaskStatus = "queued"
	TaskClaimed   TaskStatus = "claimed"
	TaskRunning   TaskStatus = "running"
	TaskVerifying TaskStatus = "verifying"
	TaskMerged    TaskStatus = "merged"
	TaskSucceeded TaskStatus = "succeeded"
	TaskFailed    TaskStatus = "failed"
	TaskBlocked   TaskStatus = "blocked"
	TaskCancelled TaskStatus = "cancelled"
)

type RunStatus string

const (
	RunRunning   RunStatus = "running"
	RunSucceeded RunStatus = "succeeded"
	RunFailed    RunStatus = "failed"
	RunTimedOut  RunStatus = "timed_out"
	RunCancelled RunStatus = "cancelled"
)

type ProposalStatus string

const (
	ProposalPending    ProposalStatus = "pending"
	ProposalApproved   ProposalStatus = "approved"
	ProposalRejected   ProposalStatus = "rejected"
	ProposalRolledBack ProposalStatus = "rolled_back"
)

// Node represents a registered compute node running the Smitharness Agent.
type Node struct {
	ID          string                 `json:"id"`
	Name        string                 `json:"name"`
	Online      bool                   `json:"online"`
	LastSeenAt  *time.Time             `json:"last_seen_at,omitempty"`
	Capabilities NodeCapabilities      `json:"capabilities"`
	CreatedAt   time.Time              `json:"created_at"`
}

type EngineCapability struct {
	Available bool     `json:"available"`
	Version   string   `json:"version,omitempty"`
	Platforms []string `json:"platforms,omitempty"`
	MCPReady  bool     `json:"mcp_ready,omitempty"`
}

type NodeCapabilities struct {
	OS             string                      `json:"os,omitempty"`
	Arch           string                      `json:"arch,omitempty"`
	AgentVersion   string                      `json:"agent_version,omitempty"`
	BrainProvider  string                      `json:"brain_provider,omitempty"`
	GodotVersion   string                      `json:"godot_version,omitempty"`
	Engines        map[string]EngineCapability `json:"engines,omitempty"`
	BlenderVersion string                      `json:"blender_version,omitempty"`
	ChromeReady    bool                        `json:"chrome_ready"`
	GitHubReady    bool                        `json:"github_ready"`
	MediaEngines   map[string]bool             `json:"media_engines,omitempty"`
	Agents         map[string]AgentStatus      `json:"agents,omitempty"`
}

// NodeSupportsEngine reports whether a compute node can execute engine-bound tasks for the given engine.
func NodeSupportsEngine(caps NodeCapabilities, engine EngineID) bool {
	eng := NormalizeEngineID(string(engine))
	if len(caps.Engines) > 0 {
		ec, ok := caps.Engines[string(eng)]
		return ok && ec.Available
	}
	// Backward compatibility: legacy compute nodes only reported godot_version and only execute Godot tasks.
	return eng == EngineGodot
}

// SupportedEngines returns the list of engine IDs that the compute node can currently execute.
func SupportedEngines(caps NodeCapabilities) []string {
	if len(caps.Engines) == 0 {
		return []string{string(EngineGodot)}
	}
	out := make([]string, 0, len(caps.Engines))
	for _, eng := range []EngineID{EngineGodot, EngineSmitharness, EngineUnreal} {
		if ec, ok := caps.Engines[string(eng)]; ok && ec.Available {
			out = append(out, string(eng))
		}
	}
	return out
}

// SupportedEnginePlatforms returns normalized "<engine>:<platform>" pairs supported by the node.
func SupportedEnginePlatforms(caps NodeCapabilities) []string {
	if len(caps.Engines) == 0 {
		return []string{string(EngineGodot) + ":web"}
	}
	out := make([]string, 0, 8)
	for _, eng := range []EngineID{EngineGodot, EngineSmitharness, EngineUnreal} {
		ec, ok := caps.Engines[string(eng)]
		if !ok || !ec.Available {
			continue
		}
		if len(ec.Platforms) == 0 {
			for _, dp := range DefaultTargetPlatforms(eng) {
				out = append(out, string(eng)+":"+dp)
			}
			continue
		}
		for _, p := range ec.Platforms {
			p = strings.ToLower(strings.TrimSpace(p))
			if p != "" {
				out = append(out, string(eng)+":"+p)
			}
		}
	}
	return out
}

// NodeSupportsEnginePlatform reports whether a node supports a specific engine + platform target.
func NodeSupportsEnginePlatform(caps NodeCapabilities, engine EngineID, platform string) bool {
	if !NodeSupportsEngine(caps, engine) {
		return false
	}
	plat := strings.ToLower(strings.TrimSpace(platform))
	if plat == "" {
		return true
	}
	want := string(NormalizeEngineID(string(engine))) + ":" + plat
	for _, pair := range SupportedEnginePlatforms(caps) {
		if pair == want {
			return true
		}
	}
	return false
}

type AgentStatus struct {
	Installed bool         `json:"installed"`
	Account   string       `json:"account,omitempty"`
	Version   string       `json:"version,omitempty"`
	Quotas    []AgentQuota `json:"quotas,omitempty"`
}

type AgentQuota struct {
	Label         string  `json:"label,omitempty"`
	Remaining     float64 `json:"remaining"`
	Unit          string  `json:"unit"`
	WindowMinutes int     `json:"window_minutes,omitempty"`
	ResetsAt      int64   `json:"resets_at,omitempty"`
}

// Project represents an individual game with its own Git repository and target engine.
type Project struct {
	ID              string          `json:"id"`
	Slug            string          `json:"slug"`
	Name            string          `json:"name"`
	Description     string          `json:"description"`
	Engine          EngineID        `json:"engine"`
	EngineConfig    json.RawMessage `json:"engine_config,omitempty"`
	TargetPlatforms []string        `json:"target_platforms,omitempty"`
	RepoURL         string          `json:"repo_url"`
	RepoVisibility  string          `json:"repo_visibility"`
	DefaultBranch   string          `json:"default_branch"`
	Phase           LifecyclePhase  `json:"phase"`
	MainSHA         string          `json:"main_sha,omitempty"`
	AutoCreateRepo  bool            `json:"auto_create_repo"`
	Bootstrapped    bool            `json:"bootstrapped"`
	MemoryMD        string          `json:"memory_md,omitempty"`
	DocsSnapshot    json.RawMessage `json:"docs_snapshot,omitempty"`
	CreatedAt       time.Time       `json:"created_at"`
	UpdatedAt       time.Time       `json:"updated_at"`
}

// Milestone groups iterative tasks toward a playable 3D build.
type Milestone struct {
	ID          string          `json:"id"`
	ProjectID   string          `json:"project_id"`
	Title       string          `json:"title"`
	Phase       LifecyclePhase  `json:"phase"`
	Goal        string          `json:"goal"`
	References  json.RawMessage `json:"references,omitempty"`
	Status      MilestoneStatus `json:"status"`
	PlanDraft   json.RawMessage `json:"plan_draft,omitempty"`
	PlannerAgent AgentID        `json:"planner_agent"`
	CreatedAt   time.Time       `json:"created_at"`
	UpdatedAt   time.Time       `json:"updated_at"`
}

// Task is an atomic unit of work inside a milestone DAG.
type Task struct {
	ID                 string          `json:"id"`
	ProjectID          string          `json:"project_id"`
	MilestoneID        string          `json:"milestone_id,omitempty"`
	Sequence           int             `json:"sequence"`
	Title              string          `json:"title"`
	Kind               TaskKind        `json:"kind"`
	Discipline         Discipline      `json:"discipline"`
	Agent              AgentID         `json:"agent"`
	RequiredPlatform   string          `json:"required_platform,omitempty"`
	Instructions       string          `json:"instructions"`
	AcceptanceCriteria []string        `json:"acceptance_criteria"`
	DependsOn          []string        `json:"depends_on"`
	Status             TaskStatus      `json:"status"`
	BaseSHA            string          `json:"base_sha,omitempty"`
	CommitSHA          string          `json:"commit_sha,omitempty"`
	MergedSHA          string          `json:"merged_sha,omitempty"`
	AttemptCount       int             `json:"attempt_count"`
	MaxAttempts        int             `json:"max_attempts"`
	ErrorSummary       string          `json:"error_summary,omitempty"`
	Payload            json.RawMessage `json:"payload,omitempty"`
	CreatedAt          time.Time       `json:"created_at"`
	UpdatedAt          time.Time       `json:"updated_at"`
}

// Run records one execution attempt of a Task on a compute node.
type Run struct {
	ID          string          `json:"id"`
	TaskID      string          `json:"task_id"`
	NodeID      string          `json:"node_id"`
	Attempt     int             `json:"attempt"`
	Status      RunStatus       `json:"status"`
	LeaseUntil  time.Time       `json:"lease_until"`
	StartedAt   time.Time       `json:"started_at"`
	FinishedAt  *time.Time      `json:"finished_at,omitempty"`
	DurationMs  int64           `json:"duration_ms"`
	ExitCode    int             `json:"exit_code"`
	Summary     string          `json:"summary,omitempty"`
	Metrics     json.RawMessage `json:"metrics,omitempty"`
	OutputJSON  json.RawMessage `json:"output_json,omitempty"`
}

// RunEvent is a structured streaming trace event for a Run.
type RunEvent struct {
	ID        int64           `json:"id"`
	RunID     string          `json:"run_id"`
	Kind      string          `json:"kind"` // system | agent | tool | harness | error | result
	Message   string          `json:"message"`
	Data      json.RawMessage `json:"data,omitempty"`
	CreatedAt time.Time       `json:"created_at"`
}

// Artifact represents a stored file (web build zip, native installer, 3D turntable render, screenshot, video, audio clip, trace).
type Artifact struct {
	ID             string    `json:"id"`
	ProjectID      string    `json:"project_id"`
	RunID          string    `json:"run_id,omitempty"`
	BuildID        string    `json:"build_id,omitempty"`
	Kind           string    `json:"kind"` // web_build | native_build | qa_video | preview_3d | screenshot | audio | doc | trace
	Filename       string    `json:"filename"`
	MediaType      string    `json:"media_type"`
	SizeBytes      int64     `json:"size_bytes"`
	SHA256         string    `json:"sha256"`
	RelPath        string    `json:"-"`
	StorageBackend string    `json:"storage_backend,omitempty"` // local | s3
	ObjectKey      string    `json:"-"`
	CreatedAt      time.Time `json:"created_at"`
}

// BuildDeliverable describes a downloadable platform package attached to a Build.
type BuildDeliverable struct {
	Platform   string  `json:"platform"`
	Kind       string  `json:"kind,omitempty"`
	Label      string  `json:"label,omitempty"`
	ArtifactID string  `json:"artifact_id,omitempty"`
	URL        string  `json:"url,omitempty"`
	SizeBytes  int64   `json:"size_bytes,omitempty"`
	SizeMB     float64 `json:"size_mb,omitempty"`
	SHA256     string  `json:"sha256,omitempty"`
}

// Build represents a verifiable, playable game build for a milestone.
type Build struct {
	ID             string          `json:"id"`
	ProjectID      string          `json:"project_id"`
	MilestoneID    string          `json:"milestone_id,omitempty"`
	RunID          string          `json:"run_id,omitempty"`
	GitSHA         string          `json:"git_sha"`
	WebArtifactID  string          `json:"web_artifact_id,omitempty"`
	Deliverables   json.RawMessage `json:"deliverables,omitempty"`
	Scorecard      json.RawMessage `json:"scorecard"`
	Previews       json.RawMessage `json:"previews,omitempty"`
	OverallScore   float64         `json:"overall_score"`
	Passed         bool            `json:"passed"`
	ProducerRating *int            `json:"producer_rating,omitempty"`
	ProducerNotes  string          `json:"producer_notes,omitempty"`
	CreatedAt      time.Time       `json:"created_at"`
}

// PlayTicket grants time-limited browser access to a Web 3D Build.
type PlayTicket struct {
	Token     string    `json:"token"`
	BuildID   string    `json:"build_id"`
	URL       string    `json:"url"`
	ExpiresAt time.Time `json:"expires_at"`
}

// EvolutionProposal tracks skill/memory improvements backed by eval diffs.
type EvolutionProposal struct {
	ID            string          `json:"id"`
	ProjectID     string          `json:"project_id,omitempty"`
	SkillName     string          `json:"skill_name"`
	FromVersion   int             `json:"from_version"`
	ToVersion     int             `json:"to_version"`
	Rationale     string          `json:"rationale"`
	DiffPatch     string          `json:"diff_patch"`
	EvalSummary   json.RawMessage `json:"eval_summary"`
	Status        ProposalStatus  `json:"status"`
	CreatedAt     time.Time       `json:"created_at"`
	UpdatedAt     time.Time       `json:"updated_at"`
}

// Lesson records a distilled failure -> fix -> check entry.
type Lesson struct {
	ID         string     `json:"id"`
	ProjectID  string     `json:"project_id"`
	Discipline Discipline `json:"discipline"`
	Agent      AgentID    `json:"agent"`
	Symptom    string     `json:"symptom"`
	RootCause  string     `json:"root_cause"`
	Resolution string     `json:"resolution"`
	CheckRule  string     `json:"check_rule,omitempty"`
	CreatedAt  time.Time  `json:"created_at"`
}

// BenchmarkRow aggregates pass rate, rework, and duration by discipline x agent.
type BenchmarkRow struct {
	Discipline    Discipline `json:"discipline"`
	Agent         AgentID    `json:"agent"`
	TotalRuns     int        `json:"total_runs"`
	SucceededRuns int        `json:"succeeded_runs"`
	PassRate      float64    `json:"pass_rate"`
	AvgDurationMs int64      `json:"avg_duration_ms"`
}

// PublicOverview is safe to display to unauthenticated visitors.
type PublicOverview struct {
	OnlineNodes   int                   `json:"online_nodes"`
	TotalNodes    int                   `json:"total_nodes"`
	ProjectCount  int                   `json:"project_count"`
	RecentBuilds  []PublicBuildSummary  `json:"recent_builds"`
}

type PublicBuildSummary struct {
	BuildID      string    `json:"build_id"`
	ProjectName  string    `json:"project_name"`
	ProjectSlug  string    `json:"project_slug"`
	Phase        LifecyclePhase `json:"phase"`
	OverallScore float64   `json:"overall_score"`
	Passed       bool      `json:"passed"`
	CreatedAt    time.Time `json:"created_at"`
}
