package store

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"embed"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/PhongFeng/Smitharness/server/internal/domain"
	"github.com/PhongFeng/Smitharness/server/internal/statemachine"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
)

//go:embed migrations/*.sql
var migrationsFS embed.FS

var (
	ErrNotFound = errors.New("not found")
	ErrConflict = errors.New("conflict")
	validSlugRe = regexp.MustCompile(`^[a-z0-9][a-z0-9-]{0,62}$`)
)

const (
	NodeOnlineWindow = 45 * time.Second
	DefaultLeaseTTL  = 5 * time.Minute
)

// Store manages PostgreSQL state and live run event fan-out.
type Store struct {
	pool     *pgxpool.Pool
	mu       sync.RWMutex
	subs     map[string]map[chan domain.RunEvent]struct{}
	reapMu   sync.Mutex
	lastReap time.Time
}

func Open(ctx context.Context, databaseURL string) (*Store, error) {
	cfg, err := pgxpool.ParseConfig(databaseURL)
	if err != nil {
		return nil, fmt.Errorf("parse database url: %w", err)
	}
	cfg.MaxConns = 10
	cfg.MinConns = 1
	pool, err := pgxpool.NewWithConfig(ctx, cfg)
	if err != nil {
		return nil, fmt.Errorf("connect postgres: %w", err)
	}
	if err := pool.Ping(ctx); err != nil {
		pool.Close()
		return nil, fmt.Errorf("ping postgres: %w", err)
	}
	s := &Store{
		pool: pool,
		subs: make(map[string]map[chan domain.RunEvent]struct{}),
	}
	if err := s.migrate(ctx); err != nil {
		pool.Close()
		return nil, err
	}
	return s, nil
}

func (s *Store) Close() {
	s.pool.Close()
}

func (s *Store) Ping(ctx context.Context) error {
	return s.pool.Ping(ctx)
}

func (s *Store) migrate(ctx context.Context) error {
	entries, err := migrationsFS.ReadDir("migrations")
	if err != nil {
		return fmt.Errorf("read migrations: %w", err)
	}
	type mig struct {
		version int
		name    string
	}
	var list []mig
	for _, e := range entries {
		if e.IsDir() || !strings.HasSuffix(e.Name(), ".sql") {
			continue
		}
		prefix, _, ok := strings.Cut(e.Name(), "_")
		if !ok {
			continue
		}
		v, err := strconv.Atoi(prefix)
		if err != nil {
			continue
		}
		list = append(list, mig{version: v, name: e.Name()})
	}
	sort.Slice(list, func(i, j int) bool { return list[i].version < list[j].version })

	if _, err := s.pool.Exec(ctx, `CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW())`); err != nil {
		return fmt.Errorf("ensure schema_migrations: %w", err)
	}

	for _, m := range list {
		var exists bool
		if err := s.pool.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM schema_migrations WHERE version=$1)`, m.version).Scan(&exists); err != nil {
			return err
		}
		if exists {
			continue
		}
		sqlBytes, err := migrationsFS.ReadFile("migrations/" + m.name)
		if err != nil {
			return err
		}
		tx, err := s.pool.Begin(ctx)
		if err != nil {
			return err
		}
		if _, err := tx.Exec(ctx, string(sqlBytes)); err != nil {
			_ = tx.Rollback(ctx)
			return fmt.Errorf("apply migration %s: %w", m.name, err)
		}
		if _, err := tx.Exec(ctx, `INSERT INTO schema_migrations(version) VALUES($1)`, m.version); err != nil {
			_ = tx.Rollback(ctx)
			return err
		}
		if err := tx.Commit(ctx); err != nil {
			return err
		}
	}
	return nil
}

// SubscribeRun returns a channel receiving live RunEvents for a given runID.
func (s *Store) SubscribeRun(runID string) (<-chan domain.RunEvent, func()) {
	ch := make(chan domain.RunEvent, 64)
	s.mu.Lock()
	if s.subs[runID] == nil {
		s.subs[runID] = make(map[chan domain.RunEvent]struct{})
	}
	s.subs[runID][ch] = struct{}{}
	s.mu.Unlock()
	cancel := func() {
		s.mu.Lock()
		if m, ok := s.subs[runID]; ok {
			delete(m, ch)
			if len(m) == 0 {
				delete(s.subs, runID)
			}
		}
		s.mu.Unlock()
	}
	return ch, cancel
}

func (s *Store) publishEvent(ev domain.RunEvent) {
	s.mu.RLock()
	defer s.mu.RUnlock()
	for ch := range s.subs[ev.RunID] {
		select {
		case ch <- ev:
		default:
		}
	}
}

func newID(prefix string) string {
	b := make([]byte, 8)
	_, _ = rand.Read(b)
	return prefix + "_" + hex.EncodeToString(b)
}

func newToken() string {
	b := make([]byte, 32)
	_, _ = rand.Read(b)
	return hex.EncodeToString(b)
}

func hashToken(tok string) string {
	sum := sha256.Sum256([]byte(tok))
	return hex.EncodeToString(sum[:])
}

func defaultJSON(raw json.RawMessage, fallback string) []byte {
	if len(strings.TrimSpace(string(raw))) == 0 {
		return []byte(fallback)
	}
	return raw
}

// ---------- Nodes ----------

func (s *Store) RegisterNode(ctx context.Context, name string) (domain.Node, string, error) {
	name = strings.TrimSpace(name)
	if name == "" {
		return domain.Node{}, "", errors.New("node name required")
	}
	id := newID("node")
	token := newToken()
	var n domain.Node
	var caps []byte
	err := s.pool.QueryRow(ctx,
		`INSERT INTO nodes(id, name, token_hash) VALUES($1, $2, $3)
		 RETURNING id, name, last_seen_at, capabilities, created_at`,
		id, name, hashToken(token),
	).Scan(&n.ID, &n.Name, &n.LastSeenAt, &caps, &n.CreatedAt)
	if err != nil {
		return domain.Node{}, "", err
	}
	_ = json.Unmarshal(caps, &n.Capabilities)
	return n, token, nil
}

func (s *Store) AuthenticateNode(ctx context.Context, token string) (domain.Node, error) {
	var n domain.Node
	var caps []byte
	err := s.pool.QueryRow(ctx,
		`SELECT id, name, last_seen_at, capabilities, created_at FROM nodes WHERE token_hash=$1`,
		hashToken(token),
	).Scan(&n.ID, &n.Name, &n.LastSeenAt, &caps, &n.CreatedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return domain.Node{}, ErrNotFound
	}
	if err != nil {
		return domain.Node{}, err
	}
	_ = json.Unmarshal(caps, &n.Capabilities)
	n.Online = n.LastSeenAt != nil && time.Since(*n.LastSeenAt) <= NodeOnlineWindow
	return n, nil
}

func (s *Store) HeartbeatNode(ctx context.Context, nodeID string, caps domain.NodeCapabilities, activeRunID string) error {
	raw, err := json.Marshal(caps)
	if err != nil {
		return err
	}
	if _, err := s.pool.Exec(ctx,
		`UPDATE nodes SET last_seen_at=NOW(), capabilities=$2 WHERE id=$1`,
		nodeID, raw,
	); err != nil {
		return err
	}
	if activeRunID != "" {
		_, _ = s.pool.Exec(ctx,
			`UPDATE runs SET lease_until=NOW() + $2::interval WHERE id=$1 AND node_id=$3 AND status='running'`,
			activeRunID, fmt.Sprintf("%d seconds", int(DefaultLeaseTTL.Seconds())), nodeID,
		)
	}
	return nil
}

func (s *Store) ListNodes(ctx context.Context) ([]domain.Node, error) {
	rows, err := s.pool.Query(ctx, `SELECT id, name, last_seen_at, capabilities, created_at FROM nodes ORDER BY created_at ASC`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := make([]domain.Node, 0)
	for rows.Next() {
		var n domain.Node
		var caps []byte
		if err := rows.Scan(&n.ID, &n.Name, &n.LastSeenAt, &caps, &n.CreatedAt); err != nil {
			return nil, err
		}
		_ = json.Unmarshal(caps, &n.Capabilities)
		n.Online = n.LastSeenAt != nil && time.Since(*n.LastSeenAt) <= NodeOnlineWindow
		out = append(out, n)
	}
	return out, rows.Err()
}

// ---------- Projects ----------

type CreateProjectInput struct {
	Slug            string
	Name            string
	Description     string
	Engine          domain.EngineID
	EngineConfig    json.RawMessage
	TargetPlatforms []string
	RepoURL         string
	RepoVisibility  string
	DefaultBranch   string
	AutoCreateRepo  bool
}

func normalizeRepoVisibility(v string) string {
	if strings.EqualFold(strings.TrimSpace(v), "public") {
		return "public"
	}
	return "private"
}

func normalizeTargetPlatforms(engine domain.EngineID, platforms []string) []string {
	seen := make(map[string]struct{}, len(platforms))
	out := make([]string, 0, len(platforms))
	for _, raw := range platforms {
		p := strings.ToLower(strings.TrimSpace(raw))
		if p == "" {
			continue
		}
		if _, dup := seen[p]; dup {
			continue
		}
		seen[p] = struct{}{}
		out = append(out, p)
	}
	if len(out) == 0 {
		return domain.DefaultTargetPlatforms(engine)
	}
	return out
}

func engineDisplayName(e domain.EngineID) string {
	switch e {
	case domain.EngineSmitharness:
		return "Smitharness Engine"
	case domain.EngineUnreal:
		return "Unreal Engine 5.9"
	default:
		return "Godot 4"
	}
}

func (s *Store) CreateProject(ctx context.Context, in CreateProjectInput) (domain.Project, *domain.Task, error) {
	slug := strings.ToLower(strings.TrimSpace(in.Slug))
	name := strings.TrimSpace(in.Name)
	if slug == "" || name == "" {
		return domain.Project{}, nil, errors.New("slug and name required")
	}
	if !validSlugRe.MatchString(slug) {
		return domain.Project{}, nil, errors.New("slug must match ^[a-z0-9][a-z0-9-]{0,62}$")
	}
	engine := domain.NormalizeEngineID(string(in.Engine))
	if in.Engine != "" && !domain.ValidEngineID(in.Engine) {
		return domain.Project{}, nil, fmt.Errorf("unsupported engine: %s", in.Engine)
	}
	platforms := normalizeTargetPlatforms(engine, in.TargetPlatforms)
	platformsJSON, _ := json.Marshal(platforms)
	engineCfg := defaultJSON(in.EngineConfig, "{}")

	branch := strings.TrimSpace(in.DefaultBranch)
	if branch == "" {
		branch = "main"
	}
	visibility := normalizeRepoVisibility(in.RepoVisibility)
	id := newID("proj")
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return domain.Project{}, nil, err
	}
	defer func() { _ = tx.Rollback(ctx) }()

	var p domain.Project
	var docsRaw, engCfgRaw, platRaw []byte
	err = tx.QueryRow(ctx, `
		INSERT INTO projects(id, slug, name, description, engine, engine_config, target_platforms, repo_url, repo_visibility, default_branch, phase, auto_create_repo)
		VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,'concept',$11)
		RETURNING id, slug, name, description, engine, engine_config, target_platforms, repo_url, repo_visibility, default_branch, phase, main_sha, auto_create_repo, bootstrapped, memory_md, docs_snapshot, created_at, updated_at
	`, id, slug, name, strings.TrimSpace(in.Description), engine, engineCfg, platformsJSON, strings.TrimSpace(in.RepoURL), visibility, branch, in.AutoCreateRepo).Scan(
		&p.ID, &p.Slug, &p.Name, &p.Description, &p.Engine, &engCfgRaw, &platRaw, &p.RepoURL, &p.RepoVisibility, &p.DefaultBranch,
		&p.Phase, &p.MainSHA, &p.AutoCreateRepo, &p.Bootstrapped, &p.MemoryMD, &docsRaw, &p.CreatedAt, &p.UpdatedAt,
	)
	if err != nil {
		return domain.Project{}, nil, err
	}
	p.EngineConfig = engCfgRaw
	_ = json.Unmarshal(platRaw, &p.TargetPlatforms)
	p.DocsSnapshot = docsRaw

	// Automatically enqueue a bootstrap task so a capable compute node initializes the starter repo.
	bootstrapPayload, _ := json.Marshal(map[string]any{
		"slug":             p.Slug,
		"name":             p.Name,
		"description":      p.Description,
		"engine":           p.Engine,
		"engine_config":    json.RawMessage(defaultJSON(p.EngineConfig, "{}")),
		"target_platforms": p.TargetPlatforms,
		"repo_url":         p.RepoURL,
		"repo_visibility":  p.RepoVisibility,
		"default_branch":   p.DefaultBranch,
		"auto_create_repo": p.AutoCreateRepo,
	})
	engLabel := engineDisplayName(p.Engine)
	taskID := newID("task")
	var t domain.Task
	var accRaw, depRaw, payRaw []byte
	err = tx.QueryRow(ctx, `
		INSERT INTO tasks(id, project_id, sequence, title, kind, discipline, agent, instructions, status, payload)
		VALUES($1,$2,0,$3,'bootstrap','tech','codex',$4,'queued',$5)
		RETURNING id, project_id, COALESCE(milestone_id,''), sequence, title, kind, discipline, agent, required_platform, instructions, acceptance_criteria, depends_on, status, base_sha, commit_sha, merged_sha, attempt_count, max_attempts, error_summary, payload, created_at, updated_at
	`, taskID, p.ID, "Bootstrap "+p.Name+" ("+engLabel+") Repository",
		fmt.Sprintf("Initialize %s starter repository and push initial commit to %s.", engLabel, p.DefaultBranch),
		bootstrapPayload).Scan(
		&t.ID, &t.ProjectID, &t.MilestoneID, &t.Sequence, &t.Title, &t.Kind, &t.Discipline, &t.Agent, &t.RequiredPlatform,
		&t.Instructions, &accRaw, &depRaw, &t.Status, &t.BaseSHA, &t.CommitSHA, &t.MergedSHA,
		&t.AttemptCount, &t.MaxAttempts, &t.ErrorSummary, &payRaw, &t.CreatedAt, &t.UpdatedAt,
	)
	if err != nil {
		return domain.Project{}, nil, err
	}
	_ = json.Unmarshal(accRaw, &t.AcceptanceCriteria)
	_ = json.Unmarshal(depRaw, &t.DependsOn)
	t.Payload = payRaw

	if err := tx.Commit(ctx); err != nil {
		return domain.Project{}, nil, err
	}
	return p, &t, nil
}

func (s *Store) ListProjects(ctx context.Context) ([]domain.Project, error) {
	rows, err := s.pool.Query(ctx, `
		SELECT id, slug, name, description, engine, engine_config, target_platforms, repo_url, repo_visibility, default_branch, phase, main_sha, auto_create_repo, bootstrapped, memory_md, docs_snapshot, created_at, updated_at
		FROM projects ORDER BY updated_at DESC
	`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := make([]domain.Project, 0)
	for rows.Next() {
		var p domain.Project
		var docsRaw, engCfgRaw, platRaw []byte
		if err := rows.Scan(&p.ID, &p.Slug, &p.Name, &p.Description, &p.Engine, &engCfgRaw, &platRaw, &p.RepoURL, &p.RepoVisibility, &p.DefaultBranch,
			&p.Phase, &p.MainSHA, &p.AutoCreateRepo, &p.Bootstrapped, &p.MemoryMD, &docsRaw, &p.CreatedAt, &p.UpdatedAt); err != nil {
			return nil, err
		}
		p.EngineConfig = engCfgRaw
		_ = json.Unmarshal(platRaw, &p.TargetPlatforms)
		p.DocsSnapshot = docsRaw
		out = append(out, p)
	}
	return out, rows.Err()
}

func (s *Store) GetProject(ctx context.Context, idOrSlug string) (domain.Project, error) {
	var p domain.Project
	var docsRaw, engCfgRaw, platRaw []byte
	err := s.pool.QueryRow(ctx, `
		SELECT id, slug, name, description, engine, engine_config, target_platforms, repo_url, repo_visibility, default_branch, phase, main_sha, auto_create_repo, bootstrapped, memory_md, docs_snapshot, created_at, updated_at
		FROM projects WHERE id=$1 OR slug=$1
	`, idOrSlug).Scan(&p.ID, &p.Slug, &p.Name, &p.Description, &p.Engine, &engCfgRaw, &platRaw, &p.RepoURL, &p.RepoVisibility, &p.DefaultBranch,
		&p.Phase, &p.MainSHA, &p.AutoCreateRepo, &p.Bootstrapped, &p.MemoryMD, &docsRaw, &p.CreatedAt, &p.UpdatedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return domain.Project{}, ErrNotFound
	}
	p.EngineConfig = engCfgRaw
	_ = json.Unmarshal(platRaw, &p.TargetPlatforms)
	p.DocsSnapshot = docsRaw
	return p, err
}

// ---------- Milestones & Planning ----------

type CreateMilestoneInput struct {
	ProjectID    string
	Title        string
	Phase        domain.LifecyclePhase
	Goal         string
	References   json.RawMessage
	PlannerAgent domain.AgentID
}

func (s *Store) CreateMilestoneAndPlan(ctx context.Context, in CreateMilestoneInput) (domain.Milestone, domain.Task, error) {
	if !domain.ValidLifecyclePhase(in.Phase) {
		in.Phase = domain.PhasePrototype
	}
	if !domain.ValidAgentID(in.PlannerAgent) {
		in.PlannerAgent = domain.AgentCodex
	}
	if strings.TrimSpace(in.Title) == "" || strings.TrimSpace(in.Goal) == "" {
		return domain.Milestone{}, domain.Task{}, errors.New("title and goal required")
	}

	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return domain.Milestone{}, domain.Task{}, err
	}
	defer func() { _ = tx.Rollback(ctx) }()

	mID := newID("ms")
	var m domain.Milestone
	var refsRaw, draftRaw []byte
	err = tx.QueryRow(ctx, `
		INSERT INTO milestones(id, project_id, title, phase, goal, ref_assets, status, planner_agent)
		VALUES($1,$2,$3,$4,$5,$6,'planning',$7)
		RETURNING id, project_id, title, phase, goal, ref_assets, status, plan_draft, planner_agent, created_at, updated_at
	`, mID, in.ProjectID, strings.TrimSpace(in.Title), in.Phase, strings.TrimSpace(in.Goal),
		defaultJSON(in.References, "[]"), in.PlannerAgent).Scan(
		&m.ID, &m.ProjectID, &m.Title, &m.Phase, &m.Goal, &refsRaw, &m.Status, &draftRaw, &m.PlannerAgent, &m.CreatedAt, &m.UpdatedAt,
	)
	if err != nil {
		return domain.Milestone{}, domain.Task{}, err
	}
	m.References, m.PlanDraft = refsRaw, draftRaw

	planPayload, _ := json.Marshal(map[string]any{
		"milestone_id": m.ID,
		"title":        m.Title,
		"phase":        m.Phase,
		"goal":         m.Goal,
		"references":   json.RawMessage(defaultJSON(in.References, "[]")),
	})
	tID := newID("task")
	var t domain.Task
	var accRaw, depRaw, payRaw []byte
	err = tx.QueryRow(ctx, `
		INSERT INTO tasks(id, project_id, milestone_id, sequence, title, kind, discipline, agent, instructions, status, payload)
		VALUES($1,$2,$3,0,$4,'plan','product',$5,$6,'queued',$7)
		RETURNING id, project_id, COALESCE(milestone_id,''), sequence, title, kind, discipline, agent, required_platform, instructions, acceptance_criteria, depends_on, status, base_sha, commit_sha, merged_sha, attempt_count, max_attempts, error_summary, payload, created_at, updated_at
	`, tID, in.ProjectID, m.ID, "Plan Milestone: "+m.Title, in.PlannerAgent, m.Goal, planPayload).Scan(
		&t.ID, &t.ProjectID, &t.MilestoneID, &t.Sequence, &t.Title, &t.Kind, &t.Discipline, &t.Agent, &t.RequiredPlatform,
		&t.Instructions, &accRaw, &depRaw, &t.Status, &t.BaseSHA, &t.CommitSHA, &t.MergedSHA,
		&t.AttemptCount, &t.MaxAttempts, &t.ErrorSummary, &payRaw, &t.CreatedAt, &t.UpdatedAt,
	)
	if err != nil {
		return domain.Milestone{}, domain.Task{}, err
	}
	_ = json.Unmarshal(accRaw, &t.AcceptanceCriteria)
	_ = json.Unmarshal(depRaw, &t.DependsOn)
	t.Payload = payRaw

	if err := tx.Commit(ctx); err != nil {
		return domain.Milestone{}, domain.Task{}, err
	}
	return m, t, nil
}

func (s *Store) ListMilestones(ctx context.Context, projectID string) ([]domain.Milestone, error) {
	rows, err := s.pool.Query(ctx, `
		SELECT id, project_id, title, phase, goal, ref_assets, status, plan_draft, planner_agent, created_at, updated_at
		FROM milestones WHERE project_id=$1 ORDER BY created_at DESC
	`, projectID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := make([]domain.Milestone, 0)
	for rows.Next() {
		var m domain.Milestone
		var refsRaw, draftRaw []byte
		if err := rows.Scan(&m.ID, &m.ProjectID, &m.Title, &m.Phase, &m.Goal, &refsRaw, &m.Status, &draftRaw, &m.PlannerAgent, &m.CreatedAt, &m.UpdatedAt); err != nil {
			return nil, err
		}
		m.References, m.PlanDraft = refsRaw, draftRaw
		out = append(out, m)
	}
	return out, rows.Err()
}

type PlannedTaskSpec struct {
	Key                string            `json:"key"`
	Title              string            `json:"title"`
	Kind               domain.TaskKind   `json:"kind"`
	Discipline         domain.Discipline `json:"discipline"`
	Agent              domain.AgentID    `json:"agent"`
	RequiredPlatform   string            `json:"required_platform,omitempty"`
	Instructions       string            `json:"instructions"`
	AcceptanceCriteria []string          `json:"acceptance_criteria"`
	DependsOnKeys      []string          `json:"depends_on"`
}

// ApproveMilestone materializes approved tasks (plus trailing verify task(s) per target platform for native engines) into the task DAG.
func (s *Store) ApproveMilestone(ctx context.Context, milestoneID string, specs []PlannedTaskSpec) ([]domain.Task, error) {
	if len(specs) == 0 {
		return nil, errors.New("at least one task is required to approve milestone")
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer func() { _ = tx.Rollback(ctx) }()

	var projectID string
	var msPhase domain.LifecyclePhase
	var currentStatus domain.MilestoneStatus
	var projEngine domain.EngineID
	var platRaw []byte
	if err := tx.QueryRow(ctx, `
		SELECT m.project_id, m.phase, m.status, p.engine, p.target_platforms
		FROM milestones m
		JOIN projects p ON p.id = m.project_id
		WHERE m.id=$1 FOR UPDATE OF m
	`, milestoneID).Scan(&projectID, &msPhase, &currentStatus, &projEngine, &platRaw); err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return nil, ErrNotFound
		}
		return nil, err
	}
	if err := statemachine.ValidateMilestoneTransition(currentStatus, domain.MilestoneActive); err != nil {
		return nil, err
	}
	var targetPlatforms []string
	_ = json.Unmarshal(platRaw, &targetPlatforms)
	normEngine := domain.NormalizeEngineID(string(projEngine))
	targetPlatforms = normalizeTargetPlatforms(normEngine, targetPlatforms)

	// Ensure trailing verify task(s) exist so every milestone outputs verifiable game build(s).
	hasVerify := false
	for _, sp := range specs {
		if sp.Kind == domain.TaskVerify {
			hasVerify = true
			break
		}
	}
	if !hasVerify {
		allKeys := make([]string, 0, len(specs))
		for i, sp := range specs {
			k := sp.Key
			if k == "" {
				k = fmt.Sprintf("step-%d", i+1)
			}
			allKeys = append(allKeys, k)
		}
		engLabel := engineDisplayName(normEngine)
		if normEngine == domain.EngineUnreal {
			for _, plat := range targetPlatforms {
				specs = append(specs, PlannedTaskSpec{
					Key:                "verify-" + plat,
					Title:              fmt.Sprintf("Verify & Package %s (%s) & Compute Scorecard", engLabel, strings.ToUpper(plat)),
					Kind:               domain.TaskVerify,
					Discipline:         domain.DisciplineQA,
					Agent:              domain.AgentCodex,
					RequiredPlatform:   plat,
					Instructions:       fmt.Sprintf("Compile C++, run headless Unreal asset/Automation checks, RunUAT BuildCookRun for %s, upload native deliverable to object storage, capture QA screenshots/video, and publish Scorecard.", plat),
					AcceptanceCriteria: []string{"UBT C++ build & Unreal headless asset/Automation tests pass", "RunUAT BuildCookRun succeeds for " + plat, "QA screenshots/video and native deliverable uploaded"},
					DependsOnKeys:      allKeys,
				})
			}
		} else {
			specs = append(specs, PlannedTaskSpec{
				Key:                "verify-build",
				Title:              fmt.Sprintf("Verify %s Build & Compute Scorecard", engLabel),
				Kind:               domain.TaskVerify,
				Discipline:         domain.DisciplineQA,
				Agent:              domain.AgentCodex,
				RequiredPlatform:   "web",
				Instructions:       fmt.Sprintf("Run %s headless checks & tests, validate assets and audio, export playable build, execute automated runtime QA, and publish Scorecard.", engLabel),
				AcceptanceCriteria: []string{"Engine headless checks and tests pass with zero errors", "Build export succeeds within bundle budget", "Automated runtime QA passes with zero console/runtime errors"},
				DependsOnKeys:      allKeys,
			})
		}
	}

	// Map logical keys to real task IDs and validate DAG uniqueness, references, and acyclicity.
	keyToID := make(map[string]string, len(specs))
	normKeys := make([]string, len(specs))
	for i, sp := range specs {
		k := strings.TrimSpace(sp.Key)
		if k == "" {
			k = fmt.Sprintf("step-%d", i+1)
		}
		if _, dup := keyToID[k]; dup {
			return nil, fmt.Errorf("duplicate task key: %s", k)
		}
		normKeys[i] = k
		keyToID[k] = newID("task")
	}

	// Validate depends_on references and detect cycles via Kahn's algorithm.
	inDegree := make(map[string]int, len(specs))
	adj := make(map[string][]string, len(specs))
	for _, k := range normKeys {
		inDegree[k] = 0
	}
	for i, sp := range specs {
		k := normKeys[i]
		seenDep := make(map[string]struct{}, len(sp.DependsOnKeys))
		for _, dk := range sp.DependsOnKeys {
			dk = strings.TrimSpace(dk)
			if dk == "" {
				continue
			}
			if dk == k {
				return nil, fmt.Errorf("task %q cannot depend on itself", k)
			}
			if _, ok := keyToID[dk]; !ok {
				return nil, fmt.Errorf("task %q depends on unknown task key %q", k, dk)
			}
			if _, dup := seenDep[dk]; dup {
				continue
			}
			seenDep[dk] = struct{}{}
			adj[dk] = append(adj[dk], k)
			inDegree[k]++
		}
	}
	queue := make([]string, 0, len(specs))
	for _, k := range normKeys {
		if inDegree[k] == 0 {
			queue = append(queue, k)
		}
	}
	visited := 0
	for len(queue) > 0 {
		cur := queue[0]
		queue = queue[1:]
		visited++
		for _, nxt := range adj[cur] {
			inDegree[nxt]--
			if inDegree[nxt] == 0 {
				queue = append(queue, nxt)
			}
		}
	}
	if visited != len(specs) {
		return nil, errors.New("task dependency graph contains a cycle")
	}

	created := make([]domain.Task, 0, len(specs))
	for i, sp := range specs {
		k := normKeys[i]
		tID := keyToID[k]
		kind := sp.Kind
		if !domain.ValidTaskKind(kind) {
			kind = domain.TaskExecute
		}
		disc := sp.Discipline
		if !domain.ValidDiscipline(disc) {
			disc = domain.DisciplineEngineDev
		}
		ag := sp.Agent
		if !domain.ValidAgentID(ag) {
			ag = domain.AgentCodex
		}
		depIDs := make([]string, 0, len(sp.DependsOnKeys))
		seenDepID := make(map[string]struct{}, len(sp.DependsOnKeys))
		for _, dk := range sp.DependsOnKeys {
			dk = strings.TrimSpace(dk)
			if target, ok := keyToID[dk]; ok && target != tID {
				if _, dup := seenDepID[target]; !dup {
					seenDepID[target] = struct{}{}
					depIDs = append(depIDs, target)
				}
			}
		}
		initStatus := domain.TaskPending
		if len(depIDs) == 0 {
			initStatus = domain.TaskQueued
		}
		accBytes, _ := json.Marshal(sp.AcceptanceCriteria)
		depBytes, _ := json.Marshal(depIDs)
		reqPlat := strings.ToLower(strings.TrimSpace(sp.RequiredPlatform))

		var t domain.Task
		var accRaw, depRaw, payRaw []byte
		err := tx.QueryRow(ctx, `
			INSERT INTO tasks(id, project_id, milestone_id, sequence, title, kind, discipline, agent, required_platform, instructions, acceptance_criteria, depends_on, status)
			VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)
			RETURNING id, project_id, COALESCE(milestone_id,''), sequence, title, kind, discipline, agent, required_platform, instructions, acceptance_criteria, depends_on, status, base_sha, commit_sha, merged_sha, attempt_count, max_attempts, error_summary, payload, created_at, updated_at
		`, tID, projectID, milestoneID, i+1, strings.TrimSpace(sp.Title), kind, disc, ag, reqPlat, strings.TrimSpace(sp.Instructions), accBytes, depBytes, initStatus).Scan(
			&t.ID, &t.ProjectID, &t.MilestoneID, &t.Sequence, &t.Title, &t.Kind, &t.Discipline, &t.Agent, &t.RequiredPlatform,
			&t.Instructions, &accRaw, &depRaw, &t.Status, &t.BaseSHA, &t.CommitSHA, &t.MergedSHA,
			&t.AttemptCount, &t.MaxAttempts, &t.ErrorSummary, &payRaw, &t.CreatedAt, &t.UpdatedAt,
		)
		if err != nil {
			return nil, err
		}
		_ = json.Unmarshal(accRaw, &t.AcceptanceCriteria)
		_ = json.Unmarshal(depRaw, &t.DependsOn)
		t.Payload = payRaw
		created = append(created, t)
	}

	draftJSON, _ := json.Marshal(map[string]any{"tasks": specs})
	if _, err := tx.Exec(ctx, `UPDATE milestones SET status='active', plan_draft=$2, updated_at=NOW() WHERE id=$1`, milestoneID, draftJSON); err != nil {
		return nil, err
	}
	if domain.ValidLifecyclePhase(msPhase) {
		if _, err := tx.Exec(ctx, `UPDATE projects SET phase=$2, updated_at=NOW() WHERE id=$1`, projectID, msPhase); err != nil {
			return nil, err
		}
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return created, nil
}

// ---------- Tasks, Leasing & Execution ----------

func (s *Store) ListTasks(ctx context.Context, projectID, milestoneID string) ([]domain.Task, error) {
	var rows pgx.Rows
	var err error
	if milestoneID != "" {
		rows, err = s.pool.Query(ctx, `
			SELECT id, project_id, COALESCE(milestone_id,''), sequence, title, kind, discipline, agent, required_platform, instructions, acceptance_criteria, depends_on, status, base_sha, commit_sha, merged_sha, attempt_count, max_attempts, error_summary, payload, created_at, updated_at
			FROM tasks WHERE project_id=$1 AND milestone_id=$2 ORDER BY sequence ASC, created_at ASC
		`, projectID, milestoneID)
	} else {
		rows, err = s.pool.Query(ctx, `
			SELECT id, project_id, COALESCE(milestone_id,''), sequence, title, kind, discipline, agent, required_platform, instructions, acceptance_criteria, depends_on, status, base_sha, commit_sha, merged_sha, attempt_count, max_attempts, error_summary, payload, created_at, updated_at
			FROM tasks WHERE project_id=$1 ORDER BY created_at DESC LIMIT 100
		`, projectID)
	}
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := make([]domain.Task, 0)
	for rows.Next() {
		var t domain.Task
		var accRaw, depRaw, payRaw []byte
		if err := rows.Scan(&t.ID, &t.ProjectID, &t.MilestoneID, &t.Sequence, &t.Title, &t.Kind, &t.Discipline, &t.Agent, &t.RequiredPlatform,
			&t.Instructions, &accRaw, &depRaw, &t.Status, &t.BaseSHA, &t.CommitSHA, &t.MergedSHA,
			&t.AttemptCount, &t.MaxAttempts, &t.ErrorSummary, &payRaw, &t.CreatedAt, &t.UpdatedAt); err != nil {
			return nil, err
		}
		_ = json.Unmarshal(accRaw, &t.AcceptanceCriteria)
		_ = json.Unmarshal(depRaw, &t.DependsOn)
		t.Payload = payRaw
		out = append(out, t)
	}
	return out, rows.Err()
}

// EnqueueVerifyTask queues an immediate deterministic Verify build on the project's current main branch (zero LLM cost).
func (s *Store) EnqueueVerifyTask(ctx context.Context, projectID, milestoneID, targetPlatform string) (domain.Task, error) {
	var msParam any
	if milestoneID != "" {
		var msProj string
		if err := s.pool.QueryRow(ctx, `SELECT project_id FROM milestones WHERE id=$1`, milestoneID).Scan(&msProj); err != nil {
			if errors.Is(err, pgx.ErrNoRows) {
				return domain.Task{}, ErrNotFound
			}
			return domain.Task{}, err
		}
		if msProj != projectID {
			return domain.Task{}, errors.New("milestone does not belong to project")
		}
		msParam = milestoneID
	}
	var projEngine domain.EngineID
	var platRaw []byte
	if err := s.pool.QueryRow(ctx, `SELECT engine, target_platforms FROM projects WHERE id=$1`, projectID).Scan(&projEngine, &platRaw); err != nil {
		projEngine = domain.EngineGodot
	}
	normEngine := domain.NormalizeEngineID(string(projEngine))
	engLabel := engineDisplayName(normEngine)
	reqPlat := strings.ToLower(strings.TrimSpace(targetPlatform))
	if reqPlat == "" {
		var plats []string
		_ = json.Unmarshal(platRaw, &plats)
		plats = normalizeTargetPlatforms(normEngine, plats)
		if len(plats) > 0 {
			reqPlat = plats[0]
		}
	}

	var t domain.Task
	var accRaw, depRaw, payRaw []byte
	accBytes, _ := json.Marshal([]string{
		"3D/2D asset checks pass",
		"Audio DSP/sync checks pass",
		engLabel + " headless checks, tests & build export succeed",
		"Automated runtime QA passes with zero runtime/console errors",
	})
	err := s.pool.QueryRow(ctx, `
		INSERT INTO tasks(id, project_id, milestone_id, sequence, title, kind, discipline, agent, required_platform, instructions, acceptance_criteria, status)
		VALUES($1,$2,$3,998,$4,'verify','qa','codex',$5,$6,$7,'queued')
		RETURNING id, project_id, COALESCE(milestone_id,''), sequence, title, kind, discipline, agent, required_platform, instructions, acceptance_criteria, depends_on, status, base_sha, commit_sha, merged_sha, attempt_count, max_attempts, error_summary, payload, created_at, updated_at
	`, newID("task"), projectID, msParam,
		fmt.Sprintf("On-Demand Deterministic %s (%s) Build & Scorecard Verify", engLabel, strings.ToUpper(reqPlat)),
		reqPlat,
		fmt.Sprintf("Run deterministic asset/audio/%s (%s)/runtime QA verification and publish Scorecard for current main.", engLabel, reqPlat),
		accBytes).Scan(
		&t.ID, &t.ProjectID, &t.MilestoneID, &t.Sequence, &t.Title, &t.Kind, &t.Discipline, &t.Agent, &t.RequiredPlatform,
		&t.Instructions, &accRaw, &depRaw, &t.Status, &t.BaseSHA, &t.CommitSHA, &t.MergedSHA,
		&t.AttemptCount, &t.MaxAttempts, &t.ErrorSummary, &payRaw, &t.CreatedAt, &t.UpdatedAt,
	)
	if err != nil {
		return domain.Task{}, err
	}
	_ = json.Unmarshal(accRaw, &t.AcceptanceCriteria)
	_ = json.Unmarshal(depRaw, &t.DependsOn)
	t.Payload = payRaw
	return t, nil
}

func (s *Store) RetryTask(ctx context.Context, taskID string) (domain.Task, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return domain.Task{}, err
	}
	defer func() { _ = tx.Rollback(ctx) }()

	var from domain.TaskStatus
	if err := tx.QueryRow(ctx, `SELECT status FROM tasks WHERE id=$1 FOR UPDATE`, taskID).Scan(&from); err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return domain.Task{}, ErrNotFound
		}
		return domain.Task{}, err
	}
	if err := statemachine.ValidateTaskTransition(from, domain.TaskQueued); err != nil {
		return domain.Task{}, err
	}
	var t domain.Task
	var accRaw, depRaw, payRaw []byte
	err = tx.QueryRow(ctx, `
		UPDATE tasks SET status='queued', error_summary='', updated_at=NOW() WHERE id=$1
		RETURNING id, project_id, COALESCE(milestone_id,''), sequence, title, kind, discipline, agent, required_platform, instructions, acceptance_criteria, depends_on, status, base_sha, commit_sha, merged_sha, attempt_count, max_attempts, error_summary, payload, created_at, updated_at
	`, taskID).Scan(&t.ID, &t.ProjectID, &t.MilestoneID, &t.Sequence, &t.Title, &t.Kind, &t.Discipline, &t.Agent, &t.RequiredPlatform,
		&t.Instructions, &accRaw, &depRaw, &t.Status, &t.BaseSHA, &t.CommitSHA, &t.MergedSHA,
		&t.AttemptCount, &t.MaxAttempts, &t.ErrorSummary, &payRaw, &t.CreatedAt, &t.UpdatedAt)
	if err != nil {
		return domain.Task{}, err
	}
	if t.Kind == domain.TaskPlan && t.MilestoneID != "" {
		if _, err := tx.Exec(ctx, `UPDATE milestones SET status='planning', updated_at=NOW() WHERE id=$1 AND status='draft'`, t.MilestoneID); err != nil {
			return domain.Task{}, err
		}
	}
	if _, err := tx.Exec(ctx, `INSERT INTO task_events(task_id, from_status, to_status, reason) VALUES($1,$2,'queued','operator_retry')`, taskID, from); err != nil {
		return domain.Task{}, err
	}
	_ = json.Unmarshal(accRaw, &t.AcceptanceCriteria)
	_ = json.Unmarshal(depRaw, &t.DependsOn)
	t.Payload = payRaw
	return t, tx.Commit(ctx)
}

type ClaimedJob struct {
	Run       domain.Run         `json:"run"`
	Task      domain.Task        `json:"task"`
	Project   domain.Project     `json:"project"`
	Milestone *domain.Milestone  `json:"milestone,omitempty"`
}

// GetRunOwnership verifies a run belongs to the authenticated node and returns the authoritative project ID and run status.
func (s *Store) GetRunOwnership(ctx context.Context, runID, nodeID string) (string, domain.RunStatus, error) {
	var projectID string
	var status domain.RunStatus
	err := s.pool.QueryRow(ctx, `
		SELECT t.project_id, r.status
		FROM runs r
		JOIN tasks t ON t.id = r.task_id
		WHERE r.id=$1 AND r.node_id=$2
	`, runID, nodeID).Scan(&projectID, &status)
	if errors.Is(err, pgx.ErrNoRows) {
		return "", "", ErrNotFound
	}
	return projectID, status, err
}

// GetRunStatus returns the current status of a run.
func (s *Store) GetRunStatus(ctx context.Context, runID string) (domain.RunStatus, error) {
	var status domain.RunStatus
	err := s.pool.QueryRow(ctx, `SELECT status FROM runs WHERE id=$1`, runID).Scan(&status)
	if errors.Is(err, pgx.ErrNoRows) {
		return "", ErrNotFound
	}
	return status, err
}

func (s *Store) reapIfDue(ctx context.Context) {
	s.reapMu.Lock()
	if time.Since(s.lastReap) < 10*time.Second {
		s.reapMu.Unlock()
		return
	}
	s.lastReap = time.Now()
	s.reapMu.Unlock()
	_ = s.ReapExpiredLeases(ctx)
}

// ReapExpiredLeases marks stale runs timed_out, requeues retryable tasks, and prunes expired play tickets.
func (s *Store) ReapExpiredLeases(ctx context.Context) error {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer func() { _ = tx.Rollback(ctx) }()

	rows, err := tx.Query(ctx, `
		UPDATE runs
		SET status='timed_out',
		    finished_at=NOW(),
		    duration_ms=GREATEST(0, (EXTRACT(EPOCH FROM (NOW() - started_at)) * 1000)::bigint),
		    summary='lease expired'
		WHERE status='running' AND lease_until < NOW()
		RETURNING task_id
	`)
	if err != nil {
		return err
	}
	var taskIDs []string
	for rows.Next() {
		var tid string
		if err := rows.Scan(&tid); err != nil {
			rows.Close()
			return err
		}
		taskIDs = append(taskIDs, tid)
	}
	rows.Close()

	for _, tid := range taskIDs {
		var attempts, maxAttempts int
		var status domain.TaskStatus
		if err := tx.QueryRow(ctx, `SELECT status, attempt_count, max_attempts FROM tasks WHERE id=$1 FOR UPDATE`, tid).Scan(&status, &attempts, &maxAttempts); err != nil {
			continue
		}
		nextStatus := domain.TaskQueued
		if attempts >= maxAttempts {
			nextStatus = domain.TaskFailed
		}
		if statemachine.CanTransitionTask(status, nextStatus) {
			if _, err := tx.Exec(ctx, `UPDATE tasks SET status=$2, error_summary='node lease expired', updated_at=NOW() WHERE id=$1`, tid, nextStatus); err != nil {
				return err
			}
			if _, err := tx.Exec(ctx, `INSERT INTO task_events(task_id, from_status, to_status, reason) VALUES($1,$2,$3,'lease_expired')`, tid, status, nextStatus); err != nil {
				return err
			}
		}
	}
	if _, err := tx.Exec(ctx, `DELETE FROM play_tickets WHERE expires_at < NOW()`); err != nil {
		return err
	}
	return tx.Commit(ctx)
}

// ClaimNextTask atomically leases the highest-priority queued task that matches the claiming node's engine & platform capabilities.
func (s *Store) ClaimNextTask(ctx context.Context, nodeID string) (*ClaimedJob, error) {
	s.reapIfDue(ctx)

	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer func() { _ = tx.Rollback(ctx) }()

	var capsRaw []byte
	var nodeCaps domain.NodeCapabilities
	if err := tx.QueryRow(ctx, `SELECT capabilities FROM nodes WHERE id=$1`, nodeID).Scan(&capsRaw); err == nil {
		_ = json.Unmarshal(capsRaw, &nodeCaps)
	}
	supportedEngines := domain.SupportedEngines(nodeCaps)
	supportedPairs := domain.SupportedEnginePlatforms(nodeCaps)
	hasBlender := strings.TrimSpace(nodeCaps.BlenderVersion) != ""

	var t domain.Task
	var accRaw, depRaw, payRaw []byte
	err = tx.QueryRow(ctx, `
		SELECT t.id, t.project_id, COALESCE(t.milestone_id,''), t.sequence, t.title, t.kind, t.discipline, t.agent, t.required_platform, t.instructions, t.acceptance_criteria, t.depends_on, t.status, t.base_sha, t.commit_sha, t.merged_sha, t.attempt_count, t.max_attempts, t.error_summary, t.payload, t.created_at, t.updated_at
		FROM tasks t
		JOIN projects p ON p.id = t.project_id
		WHERE t.status='queued'
		  AND (t.required_platform = '' OR (p.engine || ':' || t.required_platform) = ANY($2::text[]))
		  AND (
			t.kind IN ('plan', 'reflect')
			OR (t.kind = 'execute' AND t.discipline IN ('product', 'audio'))
			OR (t.kind = 'execute' AND t.discipline = 'blender_3d' AND $3::boolean)
			OR p.engine = ANY($1::text[])
		  )
		ORDER BY CASE t.kind WHEN 'bootstrap' THEN 0 WHEN 'plan' THEN 1 WHEN 'execute' THEN 2 WHEN 'verify' THEN 3 ELSE 4 END, t.created_at ASC
		FOR UPDATE OF t SKIP LOCKED
		LIMIT 1
	`, supportedEngines, supportedPairs, hasBlender).Scan(&t.ID, &t.ProjectID, &t.MilestoneID, &t.Sequence, &t.Title, &t.Kind, &t.Discipline, &t.Agent, &t.RequiredPlatform,
		&t.Instructions, &accRaw, &depRaw, &t.Status, &t.BaseSHA, &t.CommitSHA, &t.MergedSHA,
		&t.AttemptCount, &t.MaxAttempts, &t.ErrorSummary, &payRaw, &t.CreatedAt, &t.UpdatedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	if err := statemachine.ValidateTaskTransition(t.Status, domain.TaskRunning); err != nil {
		return nil, err
	}
	_ = json.Unmarshal(accRaw, &t.AcceptanceCriteria)
	_ = json.Unmarshal(depRaw, &t.DependsOn)
	t.Payload = payRaw

	t.AttemptCount++
	t.Status = domain.TaskRunning
	if _, err := tx.Exec(ctx, `UPDATE tasks SET status='running', attempt_count=$2, updated_at=NOW() WHERE id=$1`, t.ID, t.AttemptCount); err != nil {
		return nil, err
	}
	if _, err := tx.Exec(ctx, `INSERT INTO task_events(task_id, from_status, to_status, reason) VALUES($1,'queued','running',$2)`, t.ID, "claimed_by_"+nodeID); err != nil {
		return nil, err
	}

	runID := newID("run")
	leaseUntil := time.Now().Add(DefaultLeaseTTL)
	var r domain.Run
	var metricsRaw, outRaw []byte
	err = tx.QueryRow(ctx, `
		INSERT INTO runs(id, task_id, node_id, attempt, status, lease_until)
		VALUES($1,$2,$3,$4,'running',$5)
		RETURNING id, task_id, node_id, attempt, status, lease_until, started_at, finished_at, duration_ms, exit_code, summary, metrics, output_json
	`, runID, t.ID, nodeID, t.AttemptCount, leaseUntil).Scan(
		&r.ID, &r.TaskID, &r.NodeID, &r.Attempt, &r.Status, &r.LeaseUntil, &r.StartedAt, &r.FinishedAt, &r.DurationMs, &r.ExitCode, &r.Summary, &metricsRaw, &outRaw,
	)
	if err != nil {
		return nil, err
	}
	r.Metrics, r.OutputJSON = metricsRaw, outRaw

	var p domain.Project
	var docsRaw, engCfgRaw, platRaw []byte
	err = tx.QueryRow(ctx, `
		SELECT id, slug, name, description, engine, engine_config, target_platforms, repo_url, repo_visibility, default_branch, phase, main_sha, auto_create_repo, bootstrapped, memory_md, docs_snapshot, created_at, updated_at
		FROM projects WHERE id=$1
	`, t.ProjectID).Scan(&p.ID, &p.Slug, &p.Name, &p.Description, &p.Engine, &engCfgRaw, &platRaw, &p.RepoURL, &p.RepoVisibility, &p.DefaultBranch,
		&p.Phase, &p.MainSHA, &p.AutoCreateRepo, &p.Bootstrapped, &p.MemoryMD, &docsRaw, &p.CreatedAt, &p.UpdatedAt)
	if err != nil {
		return nil, err
	}
	p.EngineConfig = engCfgRaw
	_ = json.Unmarshal(platRaw, &p.TargetPlatforms)
	p.DocsSnapshot = docsRaw

	var ms *domain.Milestone
	if t.MilestoneID != "" {
		var m domain.Milestone
		var refsRaw, draftRaw []byte
		if err := tx.QueryRow(ctx, `
			SELECT id, project_id, title, phase, goal, ref_assets, status, plan_draft, planner_agent, created_at, updated_at
			FROM milestones WHERE id=$1
		`, t.MilestoneID).Scan(&m.ID, &m.ProjectID, &m.Title, &m.Phase, &m.Goal, &refsRaw, &m.Status, &draftRaw, &m.PlannerAgent, &m.CreatedAt, &m.UpdatedAt); err == nil {
			m.References, m.PlanDraft = refsRaw, draftRaw
			ms = &m
		}
	}

	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return &ClaimedJob{Run: r, Task: t, Project: p, Milestone: ms}, nil
}

func (s *Store) AppendRunEvent(ctx context.Context, runID, kind, message string, data json.RawMessage) (domain.RunEvent, error) {
	var ev domain.RunEvent
	var dataRaw []byte
	err := s.pool.QueryRow(ctx, `
		INSERT INTO run_events(run_id, kind, message, data) VALUES($1,$2,$3,$4)
		RETURNING id, run_id, kind, message, data, created_at
	`, runID, kind, message, defaultJSON(data, "{}")).Scan(&ev.ID, &ev.RunID, &ev.Kind, &ev.Message, &dataRaw, &ev.CreatedAt)
	if err != nil {
		return domain.RunEvent{}, err
	}
	ev.Data = dataRaw
	s.publishEvent(ev)
	return ev, nil
}

func (s *Store) ListRunEvents(ctx context.Context, runID string, afterID int64) ([]domain.RunEvent, error) {
	rows, err := s.pool.Query(ctx, `
		SELECT id, run_id, kind, message, data, created_at
		FROM run_events WHERE run_id=$1 AND id > $2 ORDER BY id ASC LIMIT 500
	`, runID, afterID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := make([]domain.RunEvent, 0)
	for rows.Next() {
		var ev domain.RunEvent
		var dataRaw []byte
		if err := rows.Scan(&ev.ID, &ev.RunID, &ev.Kind, &ev.Message, &dataRaw, &ev.CreatedAt); err != nil {
			return nil, err
		}
		ev.Data = dataRaw
		out = append(out, ev)
	}
	return out, rows.Err()
}

func (s *Store) ListRunsForTask(ctx context.Context, taskID string) ([]domain.Run, error) {
	rows, err := s.pool.Query(ctx, `
		SELECT id, task_id, node_id, attempt, status, lease_until, started_at, finished_at, duration_ms, exit_code, summary, metrics, output_json
		FROM runs WHERE task_id=$1 ORDER BY attempt DESC
	`, taskID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := make([]domain.Run, 0)
	for rows.Next() {
		var r domain.Run
		var metricsRaw, outRaw []byte
		if err := rows.Scan(&r.ID, &r.TaskID, &r.NodeID, &r.Attempt, &r.Status, &r.LeaseUntil, &r.StartedAt, &r.FinishedAt, &r.DurationMs, &r.ExitCode, &r.Summary, &metricsRaw, &outRaw); err != nil {
			return nil, err
		}
		r.Metrics, r.OutputJSON = metricsRaw, outRaw
		out = append(out, r)
	}
	return out, rows.Err()
}

type CompleteRunInput struct {
	Status       domain.RunStatus
	ExitCode     int
	Summary      string
	BaseSHA      string
	CommitSHA    string
	MergedSHA    string
	RepoURL      string
	MemoryMD     string
	DocsSnapshot json.RawMessage
	Metrics      json.RawMessage
	OutputJSON   json.RawMessage
	// Optional structured results for plan / verify / reflect tasks
	PlanDraft    json.RawMessage
	BuildInput   *CreateBuildInput
	Lessons      []CreateLessonInput
	Proposals    []CreateProposalInput
}

type CreateBuildInput struct {
	GitSHA        string          `json:"git_sha"`
	WebArtifactID string          `json:"web_artifact_id"`
	Deliverables  json.RawMessage `json:"deliverables"`
	Scorecard     json.RawMessage `json:"scorecard"`
	Previews      json.RawMessage `json:"previews"`
	OverallScore  float64         `json:"overall_score"`
	Passed        bool            `json:"passed"`
}

type CreateLessonInput struct {
	Discipline domain.Discipline `json:"discipline"`
	Agent      domain.AgentID    `json:"agent"`
	Symptom    string            `json:"symptom"`
	RootCause  string            `json:"root_cause"`
	Resolution string            `json:"resolution"`
	CheckRule  string            `json:"check_rule"`
}

type CreateProposalInput struct {
	SkillName   string          `json:"skill_name"`
	FromVersion int             `json:"from_version"`
	ToVersion   int             `json:"to_version"`
	Rationale   string          `json:"rationale"`
	DiffPatch   string          `json:"diff_patch"`
	EvalSummary json.RawMessage `json:"eval_summary"`
}

// CompleteRun finishes a run, advances the task & milestone state machines, unlocks dependent DAG tasks, and records builds/lessons/proposals.
func (s *Store) CompleteRun(ctx context.Context, runID, nodeID string, in CompleteRunInput) error {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer func() { _ = tx.Rollback(ctx) }()

	var taskID string
	var runStatus domain.RunStatus
	var startedAt time.Time
	err = tx.QueryRow(ctx, `SELECT task_id, status, started_at FROM runs WHERE id=$1 AND node_id=$2 FOR UPDATE`, runID, nodeID).Scan(&taskID, &runStatus, &startedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return ErrNotFound
	}
	if err != nil {
		return err
	}
	if runStatus != domain.RunRunning {
		return fmt.Errorf("%w: run %s is already %s", ErrConflict, runID, runStatus)
	}

	// Lock parent milestone first (when present) to guarantee a deadlock-free lock order before locking tasks.
	var peekMilestoneID string
	if err := tx.QueryRow(ctx, `SELECT COALESCE(milestone_id,'') FROM tasks WHERE id=$1`, taskID).Scan(&peekMilestoneID); err != nil {
		return err
	}
	var currentMsStatus domain.MilestoneStatus
	if peekMilestoneID != "" {
		if err := tx.QueryRow(ctx, `SELECT status FROM milestones WHERE id=$1 FOR UPDATE`, peekMilestoneID).Scan(&currentMsStatus); err != nil {
			return err
		}
	}

	durationMs := time.Since(startedAt).Milliseconds()
	if _, err := tx.Exec(ctx, `
		UPDATE runs
		SET status=$2, finished_at=NOW(), duration_ms=$3, exit_code=$4, summary=$5, metrics=$6, output_json=$7
		WHERE id=$1
	`, runID, in.Status, durationMs, in.ExitCode, in.Summary, defaultJSON(in.Metrics, "{}"), defaultJSON(in.OutputJSON, "{}")); err != nil {
		return err
	}

	var projectID, milestoneID string
	var kind domain.TaskKind
	var fromStatus domain.TaskStatus
	var attempts, maxAttempts int
	err = tx.QueryRow(ctx, `SELECT project_id, COALESCE(milestone_id,''), kind, status, attempt_count, max_attempts FROM tasks WHERE id=$1 FOR UPDATE`, taskID).Scan(
		&projectID, &milestoneID, &kind, &fromStatus, &attempts, &maxAttempts,
	)
	if err != nil {
		return err
	}

	var nextTaskStatus domain.TaskStatus
	if in.Status == domain.RunSucceeded {
		if in.MergedSHA != "" {
			nextTaskStatus = domain.TaskMerged
		} else {
			nextTaskStatus = domain.TaskSucceeded
		}
	} else {
		nextTaskStatus = domain.TaskFailed
	}

	if err := statemachine.ValidateTaskTransition(fromStatus, nextTaskStatus); err != nil {
		return err
	}

	errSummary := ""
	if in.Status != domain.RunSucceeded {
		errSummary = in.Summary
	}
	if _, err := tx.Exec(ctx, `
		UPDATE tasks
		SET status=$2, base_sha=CASE WHEN $3<>'' THEN $3 ELSE base_sha END,
		    commit_sha=CASE WHEN $4<>'' THEN $4 ELSE commit_sha END,
		    merged_sha=CASE WHEN $5<>'' THEN $5 ELSE merged_sha END,
		    error_summary=$6, updated_at=NOW()
		WHERE id=$1
	`, taskID, nextTaskStatus, in.BaseSHA, in.CommitSHA, in.MergedSHA, errSummary); err != nil {
		return err
	}
	if _, err := tx.Exec(ctx, `INSERT INTO task_events(task_id, from_status, to_status, reason) VALUES($1,$2,$3,$4)`, taskID, fromStatus, nextTaskStatus, in.Summary); err != nil {
		return err
	}

	// Update project metadata if provided.
	var bootstrapped *bool
	if kind == domain.TaskBootstrap && in.Status == domain.RunSucceeded {
		v := true
		bootstrapped = &v
	}
	if _, err := tx.Exec(ctx, `
		UPDATE projects
		SET repo_url = CASE WHEN $2<>'' THEN $2 ELSE repo_url END,
		    main_sha = CASE WHEN $3<>'' THEN $3 ELSE main_sha END,
		    memory_md = CASE WHEN $4<>'' THEN $4 ELSE memory_md END,
		    bootstrapped = COALESCE($5, bootstrapped),
		    docs_snapshot = CASE WHEN $6::jsonb <> '{}'::jsonb THEN $6::jsonb ELSE docs_snapshot END,
		    updated_at = NOW()
		WHERE id=$1
	`, projectID, in.RepoURL, in.MergedSHA, in.MemoryMD, bootstrapped, string(defaultJSON(in.DocsSnapshot, "{}"))); err != nil {
		return err
	}

	// Handle Plan task completion -> move milestone to awaiting_approval.
	if kind == domain.TaskPlan && milestoneID != "" {
		if in.Status == domain.RunSucceeded {
			if _, err := tx.Exec(ctx, `UPDATE milestones SET status='awaiting_approval', plan_draft=$2, updated_at=NOW() WHERE id=$1`, milestoneID, defaultJSON(in.PlanDraft, "{}")); err != nil {
				return err
			}
		} else {
			if _, err := tx.Exec(ctx, `UPDATE milestones SET status='draft', updated_at=NOW() WHERE id=$1`, milestoneID); err != nil {
				return err
			}
		}
	}

	// Record Build if supplied (e.g., from TaskVerify).
	if in.BuildInput != nil {
		buildID := newID("bld")
		var webArtID any
		if in.BuildInput.WebArtifactID != "" {
			webArtID = in.BuildInput.WebArtifactID
		}
		var msID any
		if milestoneID != "" {
			msID = milestoneID
		}
		_, err = tx.Exec(ctx, `
			INSERT INTO builds(id, project_id, milestone_id, run_id, git_sha, web_artifact_id, deliverables, scorecard, previews, overall_score, passed)
			VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
		`, buildID, projectID, msID, runID, in.BuildInput.GitSHA, webArtID,
			defaultJSON(in.BuildInput.Deliverables, "[]"),
			defaultJSON(in.BuildInput.Scorecard, "{}"), defaultJSON(in.BuildInput.Previews, "[]"),
			in.BuildInput.OverallScore, in.BuildInput.Passed)
		if err != nil {
			return err
		}
		if milestoneID != "" && in.Status == domain.RunSucceeded && statemachine.CanTransitionMilestone(currentMsStatus, domain.MilestoneReadyForReview) {
			if _, err := tx.Exec(ctx, `UPDATE milestones SET status='ready_for_review', updated_at=NOW() WHERE id=$1`, milestoneID); err != nil {
				return err
			}
		}
	}

	// Record distilled lessons & skill evolution proposals.
	for _, l := range in.Lessons {
		if _, err := tx.Exec(ctx, `
			INSERT INTO lessons(id, project_id, discipline, agent, symptom, root_cause, resolution, check_rule)
			VALUES($1,$2,$3,$4,$5,$6,$7,$8)
		`, newID("les"), projectID, l.Discipline, l.Agent, l.Symptom, l.RootCause, l.Resolution, l.CheckRule); err != nil {
			return err
		}
	}
	for _, prop := range in.Proposals {
		if _, err := tx.Exec(ctx, `
			INSERT INTO evolution_proposals(id, project_id, skill_name, from_version, to_version, rationale, diff_patch, eval_summary, status)
			VALUES($1,$2,$3,$4,$5,$6,$7,$8,'pending')
		`, newID("evo"), projectID, prop.SkillName, prop.FromVersion, prop.ToVersion, prop.Rationale, prop.DiffPatch, defaultJSON(prop.EvalSummary, "{}")); err != nil {
			return err
		}
	}

	// Unlock downstream pending tasks in the same milestone whose dependencies are all done.
	if milestoneID != "" && statemachine.IsTaskTerminalDone(nextTaskStatus) {
		if err := unlockReadyTasksTx(ctx, tx, milestoneID); err != nil {
			return err
		}
	}

	return tx.Commit(ctx)
}

func unlockReadyTasksTx(ctx context.Context, tx pgx.Tx, milestoneID string) error {
	rows, err := tx.Query(ctx, `SELECT id, status, depends_on FROM tasks WHERE milestone_id=$1 ORDER BY id ASC FOR UPDATE`, milestoneID)
	if err != nil {
		return err
	}
	type taskRow struct {
		id     string
		status domain.TaskStatus
		deps   []string
	}
	statusByID := make(map[string]domain.TaskStatus)
	var all []taskRow
	for rows.Next() {
		var r taskRow
		var depRaw []byte
		if err := rows.Scan(&r.id, &r.status, &depRaw); err != nil {
			rows.Close()
			return err
		}
		_ = json.Unmarshal(depRaw, &r.deps)
		statusByID[r.id] = r.status
		all = append(all, r)
	}
	rows.Close()

	for _, r := range all {
		if r.status != domain.TaskPending {
			continue
		}
		ready := true
		for _, dep := range r.deps {
			if !statemachine.IsTaskTerminalDone(statusByID[dep]) {
				ready = false
				break
			}
		}
		if ready {
			if _, err := tx.Exec(ctx, `UPDATE tasks SET status='queued', updated_at=NOW() WHERE id=$1`, r.id); err != nil {
				return err
			}
			if _, err := tx.Exec(ctx, `INSERT INTO task_events(task_id, from_status, to_status, reason) VALUES($1,'pending','queued','dependencies_satisfied')`, r.id); err != nil {
				return err
			}
		}
	}
	return nil
}

// ---------- Artifacts, Builds & Play Tickets ----------

func (s *Store) CreateArtifact(ctx context.Context, a domain.Artifact) (domain.Artifact, error) {
	if a.ID == "" {
		a.ID = newID("art")
	}
	if strings.TrimSpace(a.StorageBackend) == "" {
		a.StorageBackend = "local"
	}
	var runID, buildID any
	if a.RunID != "" {
		runID = a.RunID
	}
	if a.BuildID != "" {
		buildID = a.BuildID
	}
	err := s.pool.QueryRow(ctx, `
		INSERT INTO artifacts(id, project_id, run_id, build_id, kind, filename, media_type, size_bytes, sha256, rel_path, storage_backend, object_key)
		VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)
		RETURNING created_at
	`, a.ID, a.ProjectID, runID, buildID, a.Kind, a.Filename, a.MediaType, a.SizeBytes, a.SHA256, a.RelPath, a.StorageBackend, a.ObjectKey).Scan(&a.CreatedAt)
	return a, err
}

func (s *Store) GetArtifact(ctx context.Context, id string) (domain.Artifact, error) {
	var a domain.Artifact
	err := s.pool.QueryRow(ctx, `
		SELECT id, project_id, COALESCE(run_id,''), COALESCE(build_id,''), kind, filename, media_type, size_bytes, sha256, rel_path, storage_backend, object_key, created_at
		FROM artifacts WHERE id=$1
	`, id).Scan(&a.ID, &a.ProjectID, &a.RunID, &a.BuildID, &a.Kind, &a.Filename, &a.MediaType, &a.SizeBytes, &a.SHA256, &a.RelPath, &a.StorageBackend, &a.ObjectKey, &a.CreatedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return domain.Artifact{}, ErrNotFound
	}
	return a, err
}

func (s *Store) ListBuilds(ctx context.Context, projectID string) ([]domain.Build, error) {
	var rows pgx.Rows
	var err error
	if projectID != "" {
		rows, err = s.pool.Query(ctx, `
			SELECT id, project_id, COALESCE(milestone_id,''), COALESCE(run_id,''), git_sha, COALESCE(web_artifact_id,''), deliverables, scorecard, previews, overall_score, passed, producer_rating, producer_notes, created_at
			FROM builds WHERE project_id=$1 ORDER BY created_at DESC LIMIT 50
		`, projectID)
	} else {
		rows, err = s.pool.Query(ctx, `
			SELECT id, project_id, COALESCE(milestone_id,''), COALESCE(run_id,''), git_sha, COALESCE(web_artifact_id,''), deliverables, scorecard, previews, overall_score, passed, producer_rating, producer_notes, created_at
			FROM builds ORDER BY created_at DESC LIMIT 50
		`)
	}
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := make([]domain.Build, 0)
	for rows.Next() {
		var b domain.Build
		var delRaw, scRaw, prevRaw []byte
		if err := rows.Scan(&b.ID, &b.ProjectID, &b.MilestoneID, &b.RunID, &b.GitSHA, &b.WebArtifactID, &delRaw, &scRaw, &prevRaw, &b.OverallScore, &b.Passed, &b.ProducerRating, &b.ProducerNotes, &b.CreatedAt); err != nil {
			return nil, err
		}
		b.Deliverables, b.Scorecard, b.Previews = delRaw, scRaw, prevRaw
		out = append(out, b)
	}
	return out, rows.Err()
}

func (s *Store) GetBuild(ctx context.Context, buildID string) (domain.Build, error) {
	var b domain.Build
	var delRaw, scRaw, prevRaw []byte
	err := s.pool.QueryRow(ctx, `
		SELECT id, project_id, COALESCE(milestone_id,''), COALESCE(run_id,''), git_sha, COALESCE(web_artifact_id,''), deliverables, scorecard, previews, overall_score, passed, producer_rating, producer_notes, created_at
		FROM builds WHERE id=$1
	`, buildID).Scan(&b.ID, &b.ProjectID, &b.MilestoneID, &b.RunID, &b.GitSHA, &b.WebArtifactID, &delRaw, &scRaw, &prevRaw, &b.OverallScore, &b.Passed, &b.ProducerRating, &b.ProducerNotes, &b.CreatedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return domain.Build{}, ErrNotFound
	}
	b.Deliverables, b.Scorecard, b.Previews = delRaw, scRaw, prevRaw
	return b, err
}

func (s *Store) IssuePlayTicket(ctx context.Context, buildID, playBaseURL string, ttl time.Duration) (domain.PlayTicket, error) {
	b, err := s.GetBuild(ctx, buildID)
	if err != nil {
		return domain.PlayTicket{}, err
	}
	if b.WebArtifactID == "" {
		return domain.PlayTicket{}, errors.New("build has no playable web artifact")
	}
	tok := newToken()[:32]
	exp := time.Now().Add(ttl)
	_, err = s.pool.Exec(ctx, `INSERT INTO play_tickets(token, build_id, expires_at) VALUES($1,$2,$3)`, tok, buildID, exp)
	if err != nil {
		return domain.PlayTicket{}, err
	}
	base := strings.TrimRight(playBaseURL, "/")
	return domain.PlayTicket{
		Token:     tok,
		BuildID:   buildID,
		URL:       fmt.Sprintf("%s/play/%s/", base, tok),
		ExpiresAt: exp,
	}, nil
}

func (s *Store) ResolvePlayTicket(ctx context.Context, token string) (domain.Artifact, error) {
	var artID string
	var expiresAt time.Time
	err := s.pool.QueryRow(ctx, `
		SELECT COALESCE(b.web_artifact_id,''), t.expires_at
		FROM play_tickets t
		JOIN builds b ON b.id = t.build_id
		WHERE t.token = $1
	`, token).Scan(&artID, &expiresAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return domain.Artifact{}, ErrNotFound
	}
	if err != nil {
		return domain.Artifact{}, err
	}
	if time.Now().After(expiresAt) || artID == "" {
		return domain.Artifact{}, ErrNotFound
	}
	return s.GetArtifact(ctx, artID)
}

// SubmitBuildFeedback stores producer playtest rating/notes and optionally enqueues a Reflect task.
func (s *Store) SubmitBuildFeedback(ctx context.Context, buildID string, rating int, notes string, completeMilestone bool, triggerReflect bool) (*domain.Task, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer func() { _ = tx.Rollback(ctx) }()

	var projectID, milestoneID string
	err = tx.QueryRow(ctx, `
		UPDATE builds SET producer_rating=$2, producer_notes=$3 WHERE id=$1
		RETURNING project_id, COALESCE(milestone_id,'')
	`, buildID, rating, strings.TrimSpace(notes)).Scan(&projectID, &milestoneID)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	if completeMilestone && milestoneID == "" {
		_ = tx.QueryRow(ctx, `
			SELECT id FROM milestones WHERE project_id=$1 AND status IN ('ready_for_review','active','verifying','planning','awaiting_approval')
			ORDER BY created_at DESC LIMIT 1
		`, projectID).Scan(&milestoneID)
		if milestoneID != "" {
			if _, err := tx.Exec(ctx, `UPDATE builds SET milestone_id=$2 WHERE id=$1 AND milestone_id IS NULL`, buildID, milestoneID); err != nil {
				return nil, err
			}
		}
	}
	if completeMilestone && milestoneID != "" {
		var msStatus domain.MilestoneStatus
		if err := tx.QueryRow(ctx, `SELECT status FROM milestones WHERE id=$1 FOR UPDATE`, milestoneID).Scan(&msStatus); err != nil {
			return nil, err
		}
		if msStatus != domain.MilestoneArchived {
			if _, err := tx.Exec(ctx, `UPDATE milestones SET status='completed', updated_at=NOW() WHERE id=$1`, milestoneID); err != nil {
				return nil, err
			}
		}
		type cancelledTask struct {
			id   string
			from domain.TaskStatus
		}
		rows, err := tx.Query(ctx, `SELECT id, status FROM tasks WHERE milestone_id=$1 AND status IN ('pending','queued') ORDER BY id ASC FOR UPDATE`, milestoneID)
		if err != nil {
			return nil, err
		}
		var cancelled []cancelledTask
		for rows.Next() {
			var ct cancelledTask
			if err := rows.Scan(&ct.id, &ct.from); err != nil {
				rows.Close()
				return nil, err
			}
			cancelled = append(cancelled, ct)
		}
		rows.Close()
		for _, ct := range cancelled {
			if _, err := tx.Exec(ctx, `
				UPDATE tasks
				SET status='cancelled', error_summary=CASE WHEN error_summary='' THEN 'cancelled on milestone completion' ELSE error_summary END, updated_at=NOW()
				WHERE id=$1
			`, ct.id); err != nil {
				return nil, err
			}
			if _, err := tx.Exec(ctx, `INSERT INTO task_events(task_id, from_status, to_status, reason) VALUES($1,$2,'cancelled','milestone_completed')`, ct.id, ct.from); err != nil {
				return nil, err
			}
		}
	}

	var reflectTask *domain.Task
	if triggerReflect {
		payload, _ := json.Marshal(map[string]any{
			"build_id":        buildID,
			"milestone_id":    milestoneID,
			"producer_rating": rating,
			"producer_notes":  strings.TrimSpace(notes),
		})
		var msParam any
		if milestoneID != "" {
			msParam = milestoneID
		}
		var t domain.Task
		var accRaw, depRaw, payRaw []byte
		err = tx.QueryRow(ctx, `
			INSERT INTO tasks(id, project_id, milestone_id, sequence, title, kind, discipline, agent, instructions, status, payload)
			VALUES($1,$2,$3,999,'Reflect on Playtest & Update Project Memory','reflect','product','codex',$4,'queued',$5)
			RETURNING id, project_id, COALESCE(milestone_id,''), sequence, title, kind, discipline, agent, required_platform, instructions, acceptance_criteria, depends_on, status, base_sha, commit_sha, merged_sha, attempt_count, max_attempts, error_summary, payload, created_at, updated_at
		`, newID("task"), projectID, msParam, fmt.Sprintf("Analyze build %s feedback (rating=%d/5): %s. Distill lessons, update .smitharness/memory.md, and propose skill optimizations if warranted.", buildID, rating, strings.TrimSpace(notes)), payload).Scan(
			&t.ID, &t.ProjectID, &t.MilestoneID, &t.Sequence, &t.Title, &t.Kind, &t.Discipline, &t.Agent, &t.RequiredPlatform,
			&t.Instructions, &accRaw, &depRaw, &t.Status, &t.BaseSHA, &t.CommitSHA, &t.MergedSHA,
			&t.AttemptCount, &t.MaxAttempts, &t.ErrorSummary, &payRaw, &t.CreatedAt, &t.UpdatedAt,
		)
		if err != nil {
			return nil, err
		}
		_ = json.Unmarshal(accRaw, &t.AcceptanceCriteria)
		_ = json.Unmarshal(depRaw, &t.DependsOn)
		t.Payload = payRaw
		reflectTask = &t
	}
	return reflectTask, tx.Commit(ctx)
}

// ---------- Evolution: Lessons, Skill Proposals & Benchmarks ----------

func (s *Store) ListLessons(ctx context.Context, projectID string) ([]domain.Lesson, error) {
	var rows pgx.Rows
	var err error
	if projectID != "" {
		rows, err = s.pool.Query(ctx, `SELECT id, project_id, discipline, agent, symptom, root_cause, resolution, check_rule, created_at FROM lessons WHERE project_id=$1 ORDER BY created_at DESC LIMIT 100`, projectID)
	} else {
		rows, err = s.pool.Query(ctx, `SELECT id, project_id, discipline, agent, symptom, root_cause, resolution, check_rule, created_at FROM lessons ORDER BY created_at DESC LIMIT 100`)
	}
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := make([]domain.Lesson, 0)
	for rows.Next() {
		var l domain.Lesson
		if err := rows.Scan(&l.ID, &l.ProjectID, &l.Discipline, &l.Agent, &l.Symptom, &l.RootCause, &l.Resolution, &l.CheckRule, &l.CreatedAt); err != nil {
			return nil, err
		}
		out = append(out, l)
	}
	return out, rows.Err()
}

func (s *Store) ListEvolutionProposals(ctx context.Context, projectID string) ([]domain.EvolutionProposal, error) {
	var rows pgx.Rows
	var err error
	if projectID != "" {
		rows, err = s.pool.Query(ctx, `
			SELECT id, COALESCE(project_id,''), skill_name, from_version, to_version, rationale, diff_patch, eval_summary, status, created_at, updated_at
			FROM evolution_proposals WHERE project_id=$1 ORDER BY created_at DESC LIMIT 100
		`, projectID)
	} else {
		rows, err = s.pool.Query(ctx, `
			SELECT id, COALESCE(project_id,''), skill_name, from_version, to_version, rationale, diff_patch, eval_summary, status, created_at, updated_at
			FROM evolution_proposals ORDER BY created_at DESC LIMIT 100
		`)
	}
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := make([]domain.EvolutionProposal, 0)
	for rows.Next() {
		var p domain.EvolutionProposal
		var evalRaw []byte
		if err := rows.Scan(&p.ID, &p.ProjectID, &p.SkillName, &p.FromVersion, &p.ToVersion, &p.Rationale, &p.DiffPatch, &evalRaw, &p.Status, &p.CreatedAt, &p.UpdatedAt); err != nil {
			return nil, err
		}
		p.EvalSummary = evalRaw
		out = append(out, p)
	}
	return out, rows.Err()
}

func (s *Store) DecideEvolutionProposal(ctx context.Context, id string, status domain.ProposalStatus) (domain.EvolutionProposal, error) {
	switch status {
	case domain.ProposalApproved, domain.ProposalRejected, domain.ProposalRolledBack:
	default:
		return domain.EvolutionProposal{}, errors.New("invalid proposal status")
	}
	var p domain.EvolutionProposal
	var evalRaw []byte
	err := s.pool.QueryRow(ctx, `
		UPDATE evolution_proposals SET status=$2, updated_at=NOW() WHERE id=$1
		RETURNING id, COALESCE(project_id,''), skill_name, from_version, to_version, rationale, diff_patch, eval_summary, status, created_at, updated_at
	`, id, status).Scan(&p.ID, &p.ProjectID, &p.SkillName, &p.FromVersion, &p.ToVersion, &p.Rationale, &p.DiffPatch, &evalRaw, &p.Status, &p.CreatedAt, &p.UpdatedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return domain.EvolutionProposal{}, ErrNotFound
	}
	p.EvalSummary = evalRaw
	return p, err
}

func (s *Store) GetBenchmarks(ctx context.Context) ([]domain.BenchmarkRow, error) {
	rows, err := s.pool.Query(ctx, `
		SELECT t.discipline, t.agent,
		       COUNT(r.id) AS total_runs,
		       COUNT(r.id) FILTER (WHERE r.status = 'succeeded') AS succeeded_runs,
		       COALESCE(AVG(r.duration_ms), 0)::bigint AS avg_duration_ms
		FROM runs r
		JOIN tasks t ON t.id = r.task_id
		WHERE r.status <> 'running'
		GROUP BY t.discipline, t.agent
		ORDER BY t.discipline ASC, t.agent ASC
	`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := make([]domain.BenchmarkRow, 0)
	for rows.Next() {
		var row domain.BenchmarkRow
		if err := rows.Scan(&row.Discipline, &row.Agent, &row.TotalRuns, &row.SucceededRuns, &row.AvgDurationMs); err != nil {
			return nil, err
		}
		if row.TotalRuns > 0 {
			row.PassRate = float64(row.SucceededRuns) / float64(row.TotalRuns)
		}
		out = append(out, row)
	}
	return out, rows.Err()
}
