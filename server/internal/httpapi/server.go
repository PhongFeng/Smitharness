package httpapi

import (
	"context"
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/PhongFeng/Smitharness/server/internal/domain"
	"github.com/PhongFeng/Smitharness/server/internal/play"
	"github.com/PhongFeng/Smitharness/server/internal/storage"
	"github.com/PhongFeng/Smitharness/server/internal/store"
)

const (
	MaxArtifactBytes  = 128 << 20 // 128 MiB local VPS upload cap (larger native builds use S3/R2 presigned direct upload)
	maxPendingUploads = 1024
)

type Config struct {
	OperatorToken string
	ArtifactDir   string
	PlayOrigin    string
	S3            *storage.S3Presigner
}

type pendingUpload struct {
	NodeID     string
	RunID      string
	ProjectID  string
	Kind       string
	Filename   string
	MediaType  string
	ObjectKey  string
	Mode       string // single | multipart
	UploadID   string
	ExpectedSZ int64
	SHA256     string
	ExpiresAt  time.Time
}

type Server struct {
	store     *store.Store
	cfg       Config
	mux       *http.ServeMux
	uploadMu  sync.Mutex
	uploads   map[string]pendingUpload
}

func New(st *store.Store, cfg Config) *Server {
	if cfg.PlayOrigin == "" {
		cfg.PlayOrigin = "https://smitharness.agentrib.com"
	}
	s := &Server{
		store:   st,
		cfg:     cfg,
		mux:     http.NewServeMux(),
		uploads: make(map[string]pendingUpload),
	}
	s.routes()
	return s
}

func (s *Server) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("X-Content-Type-Options", "nosniff")
	s.mux.ServeHTTP(w, r)
}

func (s *Server) routes() {
	// Health check only (no operational data exposed without authentication)
	s.mux.HandleFunc("GET /healthz", s.handleHealth)

	// Operator API
	s.mux.HandleFunc("GET /api/v1/auth/check", s.requireOperator(s.handleAuthCheck))
	s.mux.HandleFunc("GET /api/v1/nodes", s.requireOperator(s.handleListNodes))
	s.mux.HandleFunc("POST /api/v1/nodes", s.requireOperator(s.handleRegisterNode))

	s.mux.HandleFunc("GET /api/v1/projects", s.requireOperator(s.handleListProjects))
	s.mux.HandleFunc("POST /api/v1/projects", s.requireOperator(s.handleCreateProject))
	s.mux.HandleFunc("GET /api/v1/projects/{id}", s.requireOperator(s.handleGetProject))
	s.mux.HandleFunc("POST /api/v1/projects/{id}/verify", s.requireOperator(s.handleTriggerVerify))

	s.mux.HandleFunc("GET /api/v1/projects/{id}/milestones", s.requireOperator(s.handleListMilestones))
	s.mux.HandleFunc("POST /api/v1/projects/{id}/milestones", s.requireOperator(s.handleCreateMilestone))
	s.mux.HandleFunc("POST /api/v1/milestones/{id}/approve", s.requireOperator(s.handleApproveMilestone))

	s.mux.HandleFunc("GET /api/v1/projects/{id}/tasks", s.requireOperator(s.handleListTasks))
	s.mux.HandleFunc("POST /api/v1/tasks/{id}/retry", s.requireOperator(s.handleRetryTask))
	s.mux.HandleFunc("GET /api/v1/tasks/{id}/runs", s.requireOperator(s.handleListTaskRuns))
	s.mux.HandleFunc("GET /api/v1/runs/{id}/events", s.requireOperator(s.handleListRunEvents))
	s.mux.HandleFunc("GET /api/v1/runs/{id}/stream", s.requireOperatorQueryAllowed(s.handleStreamRunEvents))

	s.mux.HandleFunc("GET /api/v1/builds", s.requireOperator(s.handleListBuilds))
	s.mux.HandleFunc("GET /api/v1/builds/{id}", s.requireOperator(s.handleGetBuild))
	s.mux.HandleFunc("POST /api/v1/builds/{id}/play-ticket", s.requireOperator(s.handleIssuePlayTicket))
	s.mux.HandleFunc("POST /api/v1/builds/{id}/deliverables/{idx}/download-url", s.requireOperator(s.handleDeliverableDownloadURL))
	s.mux.HandleFunc("POST /api/v1/builds/{id}/feedback", s.requireOperator(s.handleSubmitFeedback))

	s.mux.HandleFunc("GET /api/v1/artifacts/{id}/content", s.requireArtifactAccess(s.handleArtifactContent))

	s.mux.HandleFunc("GET /api/v1/evolution/lessons", s.requireOperator(s.handleListLessons))
	s.mux.HandleFunc("GET /api/v1/evolution/proposals", s.requireOperator(s.handleListProposals))
	s.mux.HandleFunc("POST /api/v1/evolution/proposals/{id}/decision", s.requireOperator(s.handleDecideProposal))
	s.mux.HandleFunc("GET /api/v1/evolution/benchmarks", s.requireOperator(s.handleBenchmarks))

	// Node (Smitharness Agent) API
	s.mux.HandleFunc("POST /api/v1/node/heartbeat", s.requireNode(s.handleNodeHeartbeat))
	s.mux.HandleFunc("POST /api/v1/node/claim", s.requireNode(s.handleNodeClaim))
	s.mux.HandleFunc("POST /api/v1/node/runs/{id}/events", s.requireNode(s.handleNodeEvent))
	s.mux.HandleFunc("POST /api/v1/node/runs/{id}/artifacts", s.requireNode(s.handleNodeUploadArtifact))
	s.mux.HandleFunc("POST /api/v1/node/runs/{id}/artifacts/presign", s.requireNode(s.handleNodePresignArtifact))
	s.mux.HandleFunc("POST /api/v1/node/runs/{id}/artifacts/commit", s.requireNode(s.handleNodeCommitArtifact))
	s.mux.HandleFunc("POST /api/v1/node/runs/{id}/artifacts/abort", s.requireNode(s.handleNodeAbortArtifact))
	s.mux.HandleFunc("POST /api/v1/node/runs/{id}/complete", s.requireNode(s.handleNodeCompleteRun))
	s.mux.HandleFunc("GET /api/v1/node/evolution/proposals", s.requireNode(s.handleNodeListProposals))

	// Playable Godot 3D Web builds (signed ticket)
	s.mux.HandleFunc("GET /play/{ticket}", s.handlePlayRedirect)
	s.mux.HandleFunc("GET /play/{ticket}/{path...}", s.handlePlayFile)
}

// ---------- Auth Middleware ----------

func bearerToken(r *http.Request) string {
	h := strings.TrimSpace(r.Header.Get("Authorization"))
	if len(h) > 7 && strings.EqualFold(h[:7], "Bearer ") {
		return strings.TrimSpace(h[7:])
	}
	return ""
}

func (s *Server) validOperatorToken(tok string) bool {
	if s.cfg.OperatorToken == "" || tok == "" {
		return false
	}
	return subtle.ConstantTimeCompare([]byte(tok), []byte(s.cfg.OperatorToken)) == 1
}

func (s *Server) requireOperator(next http.HandlerFunc) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		if !s.validOperatorToken(bearerToken(r)) {
			writeErr(w, http.StatusUnauthorized, "operator authentication required")
			return
		}
		next(w, r)
	}
}

func (s *Server) requireOperatorQueryAllowed(next http.HandlerFunc) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		tok := bearerToken(r)
		if tok == "" {
			tok = strings.TrimSpace(r.URL.Query().Get("token"))
		}
		if !s.validOperatorToken(tok) {
			writeErr(w, http.StatusUnauthorized, "operator authentication required")
			return
		}
		next(w, r)
	}
}

func (s *Server) signArtifactToken(artID string, exp int64, download bool) string {
	mac := hmac.New(sha256.New, []byte(s.cfg.OperatorToken))
	dl := "0"
	if download {
		dl = "1"
	}
	_, _ = fmt.Fprintf(mac, "artifact:%s:%d:%s", artID, exp, dl)
	return hex.EncodeToString(mac.Sum(nil))
}

func (s *Server) validArtifactSignature(artID, expStr, sig string, download bool) bool {
	if s.cfg.OperatorToken == "" || artID == "" || expStr == "" || sig == "" {
		return false
	}
	exp, err := strconv.ParseInt(expStr, 10, 64)
	if err != nil || time.Now().UTC().Unix() > exp {
		return false
	}
	want := s.signArtifactToken(artID, exp, download)
	return subtle.ConstantTimeCompare([]byte(sig), []byte(want)) == 1
}

func (s *Server) requireArtifactAccess(next http.HandlerFunc) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		if s.validOperatorToken(bearerToken(r)) {
			next(w, r)
			return
		}
		q := r.URL.Query()
		artID := r.PathValue("id")
		dl := q.Get("download") == "1"
		if s.validArtifactSignature(artID, strings.TrimSpace(q.Get("exp")), strings.TrimSpace(q.Get("sig")), dl) {
			next(w, r)
			return
		}
		if s.validOperatorToken(strings.TrimSpace(q.Get("token"))) {
			next(w, r)
			return
		}
		writeErr(w, http.StatusUnauthorized, "operator authentication required")
	}
}

type nodeHandler func(w http.ResponseWriter, r *http.Request, node domain.Node)

func (s *Server) requireNode(next nodeHandler) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		tok := bearerToken(r)
		if tok == "" {
			writeErr(w, http.StatusUnauthorized, "node authentication required")
			return
		}
		node, err := s.store.AuthenticateNode(r.Context(), tok)
		if err != nil {
			writeErr(w, http.StatusUnauthorized, "invalid node token")
			return
		}
		next(w, r, node)
	}
}

// ---------- Public Handlers ----------

func (s *Server) handleHealth(w http.ResponseWriter, r *http.Request) {
	if err := s.store.Ping(r.Context()); err != nil {
		writeJSON(w, http.StatusServiceUnavailable, map[string]string{"status": "degraded", "error": "database unavailable"})
		return
	}
	writeJSON(w, http.StatusOK, map[string]string{"status": "ok"})
}

func (s *Server) handleAuthCheck(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, map[string]any{"authenticated": true})
}

// ---------- Operator Handlers ----------

func (s *Server) handleListNodes(w http.ResponseWriter, r *http.Request) {
	nodes, err := s.store.ListNodes(r.Context())
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"nodes": nodes})
}

func (s *Server) handleRegisterNode(w http.ResponseWriter, r *http.Request) {
	var body struct {
		Name string `json:"name"`
	}
	if err := decodeJSON(r, &body); err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	node, token, err := s.store.RegisterNode(r.Context(), body.Name)
	if err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusCreated, map[string]any{"node": node, "token": token})
}

func (s *Server) handleListProjects(w http.ResponseWriter, r *http.Request) {
	projects, err := s.store.ListProjects(r.Context())
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"projects": projects})
}

func (s *Server) handleCreateProject(w http.ResponseWriter, r *http.Request) {
	var body struct {
		Slug            string          `json:"slug"`
		Name            string          `json:"name"`
		Description     string          `json:"description"`
		Engine          domain.EngineID `json:"engine"`
		EngineConfig    json.RawMessage `json:"engine_config"`
		TargetPlatforms []string        `json:"target_platforms"`
		RepoURL         string          `json:"repo_url"`
		RepoVisibility  string          `json:"repo_visibility"`
		DefaultBranch   string          `json:"default_branch"`
		AutoCreateRepo  bool            `json:"auto_create_repo"`
	}
	if err := decodeJSON(r, &body); err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	proj, bootTask, err := s.store.CreateProject(r.Context(), store.CreateProjectInput{
		Slug:            body.Slug,
		Name:            body.Name,
		Description:     body.Description,
		Engine:          body.Engine,
		EngineConfig:    body.EngineConfig,
		TargetPlatforms: body.TargetPlatforms,
		RepoURL:         body.RepoURL,
		RepoVisibility:  body.RepoVisibility,
		DefaultBranch:   body.DefaultBranch,
		AutoCreateRepo:  body.AutoCreateRepo,
	})
	if err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusCreated, map[string]any{"project": proj, "bootstrap_task": bootTask})
}

func (s *Server) handleGetProject(w http.ResponseWriter, r *http.Request) {
	proj, err := s.store.GetProject(r.Context(), r.PathValue("id"))
	if errors.Is(err, store.ErrNotFound) {
		writeErr(w, http.StatusNotFound, "project not found")
		return
	}
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, proj)
}

func (s *Server) handleTriggerVerify(w http.ResponseWriter, r *http.Request) {
	proj, err := s.store.GetProject(r.Context(), r.PathValue("id"))
	if errors.Is(err, store.ErrNotFound) {
		writeErr(w, http.StatusNotFound, "project not found")
		return
	}
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	var body struct {
		MilestoneID    string `json:"milestone_id"`
		TargetPlatform string `json:"target_platform"`
	}
	_ = decodeJSON(r, &body)
	task, err := s.store.EnqueueVerifyTask(r.Context(), proj.ID, strings.TrimSpace(body.MilestoneID), strings.TrimSpace(body.TargetPlatform))
	if err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusCreated, map[string]any{"task": task})
}

func (s *Server) handleListMilestones(w http.ResponseWriter, r *http.Request) {
	proj, err := s.store.GetProject(r.Context(), r.PathValue("id"))
	if errors.Is(err, store.ErrNotFound) {
		writeErr(w, http.StatusNotFound, "project not found")
		return
	}
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	list, err := s.store.ListMilestones(r.Context(), proj.ID)
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"milestones": list})
}

func (s *Server) handleCreateMilestone(w http.ResponseWriter, r *http.Request) {
	proj, err := s.store.GetProject(r.Context(), r.PathValue("id"))
	if errors.Is(err, store.ErrNotFound) {
		writeErr(w, http.StatusNotFound, "project not found")
		return
	}
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	var body struct {
		Title        string                `json:"title"`
		Phase        domain.LifecyclePhase `json:"phase"`
		Goal         string                `json:"goal"`
		References   json.RawMessage       `json:"references"`
		PlannerAgent domain.AgentID        `json:"planner_agent"`
	}
	if err := decodeJSON(r, &body); err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	ms, planTask, err := s.store.CreateMilestoneAndPlan(r.Context(), store.CreateMilestoneInput{
		ProjectID:    proj.ID,
		Title:        body.Title,
		Phase:        body.Phase,
		Goal:         body.Goal,
		References:   body.References,
		PlannerAgent: body.PlannerAgent,
	})
	if err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusCreated, map[string]any{"milestone": ms, "plan_task": planTask})
}

func (s *Server) handleApproveMilestone(w http.ResponseWriter, r *http.Request) {
	var body struct {
		Tasks []store.PlannedTaskSpec `json:"tasks"`
	}
	if err := decodeJSON(r, &body); err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	tasks, err := s.store.ApproveMilestone(r.Context(), r.PathValue("id"), body.Tasks)
	if errors.Is(err, store.ErrNotFound) {
		writeErr(w, http.StatusNotFound, "milestone not found")
		return
	}
	if err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"tasks": tasks})
}

func (s *Server) handleListTasks(w http.ResponseWriter, r *http.Request) {
	proj, err := s.store.GetProject(r.Context(), r.PathValue("id"))
	if errors.Is(err, store.ErrNotFound) {
		writeErr(w, http.StatusNotFound, "project not found")
		return
	}
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	msID := strings.TrimSpace(r.URL.Query().Get("milestone_id"))
	tasks, err := s.store.ListTasks(r.Context(), proj.ID, msID)
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"tasks": tasks})
}

func (s *Server) handleRetryTask(w http.ResponseWriter, r *http.Request) {
	t, err := s.store.RetryTask(r.Context(), r.PathValue("id"))
	if errors.Is(err, store.ErrNotFound) {
		writeErr(w, http.StatusNotFound, "task not found")
		return
	}
	if err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, t)
}

func (s *Server) handleListTaskRuns(w http.ResponseWriter, r *http.Request) {
	runs, err := s.store.ListRunsForTask(r.Context(), r.PathValue("id"))
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"runs": runs})
}

func (s *Server) handleListRunEvents(w http.ResponseWriter, r *http.Request) {
	afterID, _ := strconv.ParseInt(r.URL.Query().Get("after_id"), 10, 64)
	events, err := s.store.ListRunEvents(r.Context(), r.PathValue("id"), afterID)
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"events": events})
}

func (s *Server) handleStreamRunEvents(w http.ResponseWriter, r *http.Request) {
	runID := r.PathValue("id")
	afterStr := strings.TrimSpace(r.URL.Query().Get("after_id"))
	if afterStr == "" {
		afterStr = strings.TrimSpace(r.Header.Get("Last-Event-ID"))
	}
	afterID, _ := strconv.ParseInt(afterStr, 10, 64)

	flusher, ok := w.(http.Flusher)
	if !ok {
		writeErr(w, http.StatusInternalServerError, "streaming unsupported")
		return
	}
	w.Header().Set("Content-Type", "text/event-stream")
	w.Header().Set("Cache-Control", "no-cache")
	w.Header().Set("Connection", "keep-alive")
	w.Header().Set("X-Accel-Buffering", "no")

	subCh, cancel := s.store.SubscribeRun(runID)
	defer cancel()

	// Replay full backlog in paginated 500-event batches so large traces never lose events.
	for {
		history, err := s.store.ListRunEvents(r.Context(), runID, afterID)
		if err != nil {
			break
		}
		for _, ev := range history {
			if ev.ID > afterID {
				afterID = ev.ID
			}
			sendSSE(w, ev)
		}
		flusher.Flush()
		if len(history) < 500 {
			break
		}
	}

	isTerminal := func() bool {
		st, err := s.store.GetRunStatus(r.Context(), runID)
		if err != nil {
			return false
		}
		return st != domain.RunRunning
	}
	if isTerminal() {
		return
	}

	ticker := time.NewTicker(15 * time.Second)
	defer ticker.Stop()
	for {
		select {
		case <-r.Context().Done():
			return
		case ev := <-subCh:
			if ev.ID <= afterID {
				continue
			}
			afterID = ev.ID
			sendSSE(w, ev)
			flusher.Flush()
		case <-ticker.C:
			if isTerminal() {
				// Drain any final events written just before completion.
				if tail, err := s.store.ListRunEvents(r.Context(), runID, afterID); err == nil {
					for _, ev := range tail {
						if ev.ID > afterID {
							afterID = ev.ID
							sendSSE(w, ev)
						}
					}
					flusher.Flush()
				}
				return
			}
			_, _ = io.WriteString(w, ": ping\n\n")
			flusher.Flush()
		}
	}
}

func sendSSE(w http.ResponseWriter, ev domain.RunEvent) {
	b, err := json.Marshal(ev)
	if err != nil {
		return
	}
	_, _ = fmt.Fprintf(w, "id: %d\nevent: run_event\ndata: %s\n\n", ev.ID, b)
}

func (s *Server) handleListBuilds(w http.ResponseWriter, r *http.Request) {
	projectID := strings.TrimSpace(r.URL.Query().Get("project_id"))
	if projectID != "" {
		if proj, err := s.store.GetProject(r.Context(), projectID); err == nil {
			projectID = proj.ID
		}
	}
	builds, err := s.store.ListBuilds(r.Context(), projectID)
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"builds": builds})
}

func (s *Server) handleGetBuild(w http.ResponseWriter, r *http.Request) {
	b, err := s.store.GetBuild(r.Context(), r.PathValue("id"))
	if errors.Is(err, store.ErrNotFound) {
		writeErr(w, http.StatusNotFound, "build not found")
		return
	}
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, b)
}

func (s *Server) handleIssuePlayTicket(w http.ResponseWriter, r *http.Request) {
	ticket, err := s.store.IssuePlayTicket(r.Context(), r.PathValue("id"), s.cfg.PlayOrigin, 2*time.Hour)
	if errors.Is(err, store.ErrNotFound) {
		writeErr(w, http.StatusNotFound, "build not found")
		return
	}
	if err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusCreated, ticket)
}

func (s *Server) handleSubmitFeedback(w http.ResponseWriter, r *http.Request) {
	var body struct {
		Rating            int    `json:"rating"`
		Notes             string `json:"notes"`
		CompleteMilestone bool   `json:"complete_milestone"`
		TriggerReflect    *bool  `json:"trigger_reflect"`
	}
	if err := decodeJSON(r, &body); err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	if body.Rating < 1 || body.Rating > 5 {
		writeErr(w, http.StatusBadRequest, "rating must be between 1 and 5")
		return
	}
	reflect := true
	if body.TriggerReflect != nil {
		reflect = *body.TriggerReflect
	}
	task, err := s.store.SubmitBuildFeedback(r.Context(), r.PathValue("id"), body.Rating, body.Notes, body.CompleteMilestone, reflect)
	if errors.Is(err, store.ErrNotFound) {
		writeErr(w, http.StatusNotFound, "build not found")
		return
	}
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"status": "recorded", "reflect_task": task})
}

func (s *Server) handleDeliverableDownloadURL(w http.ResponseWriter, r *http.Request) {
	idx, err := strconv.Atoi(r.PathValue("idx"))
	if err != nil || idx < 0 {
		writeErr(w, http.StatusBadRequest, "invalid deliverable index")
		return
	}
	b, err := s.store.GetBuild(r.Context(), r.PathValue("id"))
	if errors.Is(err, store.ErrNotFound) {
		writeErr(w, http.StatusNotFound, "build not found")
		return
	}
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	var deliverables []domain.BuildDeliverable
	if len(b.Deliverables) > 0 {
		_ = json.Unmarshal(b.Deliverables, &deliverables)
	}
	if idx >= len(deliverables) {
		writeErr(w, http.StatusNotFound, "deliverable not found")
		return
	}
	del := deliverables[idx]
	expiresAt := time.Now().UTC().Add(15 * time.Minute)
	if del.ArtifactID != "" {
		art, err := s.store.GetArtifact(r.Context(), del.ArtifactID)
		if errors.Is(err, store.ErrNotFound) {
			writeErr(w, http.StatusNotFound, "deliverable artifact not found")
			return
		}
		if err != nil {
			writeErr(w, http.StatusInternalServerError, err.Error())
			return
		}
		if art.StorageBackend == "s3" {
			if s.cfg.S3 == nil {
				writeErr(w, http.StatusServiceUnavailable, "object storage not configured")
				return
			}
			dlURL, err := s.cfg.S3.PresignGetObject(art.ObjectKey, art.Filename, false, 15*time.Minute)
			if err != nil {
				writeErr(w, http.StatusInternalServerError, err.Error())
				return
			}
			writeJSON(w, http.StatusOK, map[string]any{
				"url":        dlURL,
				"filename":   art.Filename,
				"platform":   del.Platform,
				"size_bytes": art.SizeBytes,
				"sha256":     art.SHA256,
				"expires_at": expiresAt,
			})
			return
		}
		exp := expiresAt.Unix()
		sig := s.signArtifactToken(art.ID, exp, true)
		writeJSON(w, http.StatusOK, map[string]any{
			"url":        fmt.Sprintf("/api/v1/artifacts/%s/content?download=1&exp=%d&sig=%s", art.ID, exp, sig),
			"filename":   art.Filename,
			"platform":   del.Platform,
			"size_bytes": art.SizeBytes,
			"sha256":     art.SHA256,
			"expires_at": expiresAt,
		})
		return
	}
	if del.URL != "" {
		if !isSafeExternalURL(del.URL) {
			writeErr(w, http.StatusBadRequest, "deliverable URL uses unsupported scheme")
			return
		}
		writeJSON(w, http.StatusOK, map[string]any{
			"url":        del.URL,
			"filename":   del.Label,
			"platform":   del.Platform,
			"size_bytes": del.SizeBytes,
			"sha256":     del.SHA256,
			"expires_at": expiresAt,
		})
		return
	}
	writeErr(w, http.StatusNotFound, "deliverable has no downloadable artifact")
}

func (s *Server) handleArtifactContent(w http.ResponseWriter, r *http.Request) {
	art, err := s.store.GetArtifact(r.Context(), r.PathValue("id"))
	if errors.Is(err, store.ErrNotFound) {
		writeErr(w, http.StatusNotFound, "artifact not found")
		return
	}
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	if art.StorageBackend == "s3" {
		if s.cfg.S3 == nil {
			writeErr(w, http.StatusServiceUnavailable, "object storage not configured")
			return
		}
		forceDownload := r.URL.Query().Get("download") == "1"
		inline := !forceDownload && isSafeInlineMediaType(art.MediaType)
		dlURL, err := s.cfg.S3.PresignGetObject(art.ObjectKey, art.Filename, inline, 15*time.Minute)
		if err != nil {
			writeErr(w, http.StatusInternalServerError, err.Error())
			return
		}
		http.Redirect(w, r, dlURL, http.StatusTemporaryRedirect)
		return
	}
	fullPath, err := safePathWithin(s.cfg.ArtifactDir, filepath.Join(s.cfg.ArtifactDir, filepath.FromSlash(art.RelPath)))
	if err != nil {
		writeErr(w, http.StatusBadRequest, "invalid artifact path")
		return
	}
	f, err := os.Open(fullPath)
	if err != nil {
		writeErr(w, http.StatusNotFound, "artifact file missing")
		return
	}
	defer f.Close()
	w.Header().Set("Content-Security-Policy", "default-src 'none'; sandbox")
	w.Header().Set("Referrer-Policy", "no-referrer")
	if art.MediaType != "" {
		w.Header().Set("Content-Type", art.MediaType)
	}
	disp := "attachment"
	if r.URL.Query().Get("download") != "1" && isSafeInlineMediaType(art.MediaType) {
		disp = "inline"
	}
	w.Header().Set("Content-Disposition", fmt.Sprintf(`%s; filename=%q`, disp, filepath.Base(art.Filename)))
	http.ServeContent(w, r, art.Filename, art.CreatedAt, f)
}

func (s *Server) handleListLessons(w http.ResponseWriter, r *http.Request) {
	projectID := strings.TrimSpace(r.URL.Query().Get("project_id"))
	if projectID != "" {
		if proj, err := s.store.GetProject(r.Context(), projectID); err == nil {
			projectID = proj.ID
		}
	}
	lessons, err := s.store.ListLessons(r.Context(), projectID)
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"lessons": lessons})
}

func (s *Server) handleListProposals(w http.ResponseWriter, r *http.Request) {
	projectID := strings.TrimSpace(r.URL.Query().Get("project_id"))
	if projectID != "" {
		if proj, err := s.store.GetProject(r.Context(), projectID); err == nil {
			projectID = proj.ID
		}
	}
	props, err := s.store.ListEvolutionProposals(r.Context(), projectID)
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"proposals": props})
}

func (s *Server) handleDecideProposal(w http.ResponseWriter, r *http.Request) {
	var body struct {
		Status domain.ProposalStatus `json:"status"`
	}
	if err := decodeJSON(r, &body); err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	prop, err := s.store.DecideEvolutionProposal(r.Context(), r.PathValue("id"), body.Status)
	if errors.Is(err, store.ErrNotFound) {
		writeErr(w, http.StatusNotFound, "proposal not found")
		return
	}
	if err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, prop)
}

func (s *Server) handleBenchmarks(w http.ResponseWriter, r *http.Request) {
	rows, err := s.store.GetBenchmarks(r.Context())
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"benchmarks": rows})
}

// ---------- Node (Smitharness Agent) Handlers ----------

func (s *Server) handleNodeHeartbeat(w http.ResponseWriter, r *http.Request, node domain.Node) {
	var body struct {
		Capabilities domain.NodeCapabilities `json:"capabilities"`
		ActiveRunID  string                  `json:"active_run_id"`
	}
	if err := decodeJSON(r, &body); err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	if err := s.store.HeartbeatNode(r.Context(), node.ID, body.Capabilities, body.ActiveRunID); err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"ok": true, "server_time": time.Now().UTC()})
}

func (s *Server) handleNodeClaim(w http.ResponseWriter, r *http.Request, node domain.Node) {
	job, err := s.store.ClaimNextTask(r.Context(), node.ID)
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	if job == nil {
		w.WriteHeader(http.StatusNoContent)
		return
	}
	writeJSON(w, http.StatusOK, job)
}

func (s *Server) requireOwnedRun(w http.ResponseWriter, r *http.Request, node domain.Node) (string, string, bool) {
	runID := strings.TrimSpace(r.PathValue("id"))
	if runID == "" || strings.ContainsAny(runID, `/\`) || strings.Contains(runID, "..") {
		writeErr(w, http.StatusBadRequest, "invalid run id")
		return "", "", false
	}
	projectID, _, err := s.store.GetRunOwnership(r.Context(), runID, node.ID)
	if errors.Is(err, store.ErrNotFound) {
		writeErr(w, http.StatusForbidden, "run not found or not owned by node")
		return "", "", false
	}
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return "", "", false
	}
	return runID, projectID, true
}

func (s *Server) handleNodeEvent(w http.ResponseWriter, r *http.Request, node domain.Node) {
	runID, _, ok := s.requireOwnedRun(w, r, node)
	if !ok {
		return
	}
	var body struct {
		Kind    string          `json:"kind"`
		Message string          `json:"message"`
		Data    json.RawMessage `json:"data"`
	}
	if err := decodeJSON(r, &body); err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	if body.Kind == "" {
		body.Kind = "agent"
	}
	ev, err := s.store.AppendRunEvent(r.Context(), runID, body.Kind, body.Message, body.Data)
	if err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusCreated, ev)
}

func (s *Server) handleNodeUploadArtifact(w http.ResponseWriter, r *http.Request, node domain.Node) {
	runID, projectID, ok := s.requireOwnedRun(w, r, node)
	if !ok {
		return
	}
	kind := strings.TrimSpace(r.URL.Query().Get("kind"))
	filename := sanitizeArtifactFilename(r.URL.Query().Get("filename"))
	mediaType := strings.TrimSpace(r.URL.Query().Get("media_type"))
	expectedSHA := strings.TrimSpace(r.URL.Query().Get("sha256"))

	if kind == "" || filename == "" {
		writeErr(w, http.StatusBadRequest, "kind and valid filename query params are required")
		return
	}
	if mediaType == "" {
		mediaType = "application/octet-stream"
	}
	projDir, err := safePathWithin(s.cfg.ArtifactDir, filepath.Join(s.cfg.ArtifactDir, projectID))
	if err != nil {
		writeErr(w, http.StatusBadRequest, "invalid project storage path")
		return
	}
	if err := os.MkdirAll(projDir, 0o700); err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}

	tmp, err := os.CreateTemp(projDir, "upload-*.tmp")
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	tmpPath := tmp.Name()
	defer func() {
		if tmpPath != "" {
			_ = os.Remove(tmpPath)
		}
	}()

	h := sha256.New()
	limited := io.LimitReader(r.Body, MaxArtifactBytes+1)
	written, err := io.Copy(io.MultiWriter(tmp, h), limited)
	_ = tmp.Close()
	if err != nil {
		writeErr(w, http.StatusBadRequest, "failed reading artifact body")
		return
	}
	if written > MaxArtifactBytes {
		writeErr(w, http.StatusRequestEntityTooLarge, "artifact exceeds max size")
		return
	}
	actualSHA := hex.EncodeToString(h.Sum(nil))
	if expectedSHA != "" && !strings.EqualFold(expectedSHA, actualSHA) {
		writeErr(w, http.StatusBadRequest, "sha256 mismatch")
		return
	}

	relPath := filepath.ToSlash(filepath.Join(projectID, fmt.Sprintf("%s_%s_%s", runID, actualSHA[:12], filename)))
	finalPath, err := safePathWithin(s.cfg.ArtifactDir, filepath.Join(s.cfg.ArtifactDir, filepath.FromSlash(relPath)))
	if err != nil {
		writeErr(w, http.StatusBadRequest, "invalid artifact destination path")
		return
	}
	if err := os.Rename(tmpPath, finalPath); err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	tmpPath = ""

	art, err := s.store.CreateArtifact(r.Context(), domain.Artifact{
		ProjectID:      projectID,
		RunID:          runID,
		Kind:           kind,
		Filename:       filename,
		MediaType:      mediaType,
		SizeBytes:      written,
		SHA256:         actualSHA,
		RelPath:        relPath,
		StorageBackend: "local",
	})
	if err != nil {
		_ = os.Remove(finalPath)
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	writeJSON(w, http.StatusCreated, art)
}

func (s *Server) handleNodePresignArtifact(w http.ResponseWriter, r *http.Request, node domain.Node) {
	if s.cfg.S3 == nil {
		writeErr(w, http.StatusServiceUnavailable, "object storage not configured for large native builds")
		return
	}
	runID, projectID, ok := s.requireOwnedRun(w, r, node)
	if !ok {
		return
	}
	var body struct {
		ProjectID     string `json:"project_id"`
		Kind          string `json:"kind"`
		Filename      string `json:"filename"`
		MediaType     string `json:"media_type"`
		SizeBytes     int64  `json:"size_bytes"`
		SHA256        string `json:"sha256"`
		PartSizeBytes int64  `json:"part_size_bytes"`
	}
	if err := decodeJSON(r, &body); err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	filename := sanitizeArtifactFilename(body.Filename)
	if body.Kind == "" || filename == "" {
		writeErr(w, http.StatusBadRequest, "kind and valid filename are required")
		return
	}
	if body.SizeBytes <= 0 || body.SizeBytes > storage.MaxExternalBytes {
		writeErr(w, http.StatusBadRequest, "size_bytes must be between 1 and 10 GiB")
		return
	}
	mediaType := strings.TrimSpace(body.MediaType)
	if mediaType == "" {
		mediaType = "application/octet-stream"
	}
	partSize := body.PartSizeBytes
	if partSize < 5<<20 || partSize > 256<<20 {
		partSize = storage.DefaultPartSizeBytes
	}

	tokBytes := make([]byte, 16)
	_, _ = rand.Read(tokBytes)
	token := hex.EncodeToString(tokBytes)
	shaPrefix := sanitizeHexPrefix(body.SHA256, 12)
	if shaPrefix == "" {
		shaPrefix = token[:12]
	}
	objectKey := fmt.Sprintf("%s/%s/%s_%s", projectID, runID, shaPrefix, filename)
	ttl := 2 * time.Hour
	expiresAt := time.Now().UTC().Add(ttl)

	if body.SizeBytes < partSize {
		putURL, err := s.cfg.S3.PresignPutObject(objectKey, ttl)
		if err != nil {
			writeErr(w, http.StatusInternalServerError, err.Error())
			return
		}
		if !s.recordPendingUpload(token, pendingUpload{
			NodeID: node.ID, RunID: runID, ProjectID: projectID, Kind: body.Kind, Filename: filename,
			MediaType: mediaType, ObjectKey: objectKey, Mode: "single",
			ExpectedSZ: body.SizeBytes, SHA256: strings.ToLower(strings.TrimSpace(body.SHA256)), ExpiresAt: expiresAt,
		}) {
			writeErr(w, http.StatusTooManyRequests, "too many pending uploads")
			return
		}
		writeJSON(w, http.StatusOK, map[string]any{
			"mode":           "single",
			"artifact_token": token,
			"object_key":     objectKey,
			"put_url":        putURL,
			"expires_at":     expiresAt,
		})
		return
	}

	partCount := int((body.SizeBytes + partSize - 1) / partSize)
	if partCount > storage.MaxMultipartParts {
		writeErr(w, http.StatusBadRequest, "too many multipart chunks")
		return
	}
	uploadID, err := s.cfg.S3.CreateMultipartUpload(r.Context(), objectKey, mediaType)
	if err != nil {
		writeErr(w, http.StatusBadGateway, err.Error())
		return
	}
	type partURLSpec struct {
		PartNumber int    `json:"part_number"`
		PutURL     string `json:"put_url"`
	}
	partURLs := make([]partURLSpec, 0, partCount)
	for i := 1; i <= partCount; i++ {
		u, err := s.cfg.S3.PresignUploadPart(objectKey, uploadID, i, ttl)
		if err != nil {
			_ = s.cfg.S3.AbortMultipartUpload(r.Context(), objectKey, uploadID)
			writeErr(w, http.StatusInternalServerError, err.Error())
			return
		}
		partURLs = append(partURLs, partURLSpec{PartNumber: i, PutURL: u})
	}
	if !s.recordPendingUpload(token, pendingUpload{
		NodeID: node.ID, RunID: runID, ProjectID: projectID, Kind: body.Kind, Filename: filename,
		MediaType: mediaType, ObjectKey: objectKey, Mode: "multipart", UploadID: uploadID,
		ExpectedSZ: body.SizeBytes, SHA256: strings.ToLower(strings.TrimSpace(body.SHA256)), ExpiresAt: expiresAt,
	}) {
		_ = s.cfg.S3.AbortMultipartUpload(r.Context(), objectKey, uploadID)
		writeErr(w, http.StatusTooManyRequests, "too many pending uploads")
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"mode":            "multipart",
		"artifact_token":  token,
		"object_key":      objectKey,
		"upload_id":       uploadID,
		"part_size_bytes": partSize,
		"part_urls":       partURLs,
		"expires_at":      expiresAt,
	})
}

func (s *Server) handleNodeCommitArtifact(w http.ResponseWriter, r *http.Request, node domain.Node) {
	if s.cfg.S3 == nil {
		writeErr(w, http.StatusServiceUnavailable, "object storage not configured")
		return
	}
	runID, _, ok := s.requireOwnedRun(w, r, node)
	if !ok {
		return
	}
	var body struct {
		ArtifactToken string                  `json:"artifact_token"`
		Parts         []storage.CompletedPart `json:"parts"`
		SHA256        string                  `json:"sha256"`
		SizeBytes     int64                   `json:"size_bytes"`
	}
	if err := decodeJSON(r, &body); err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	token := strings.TrimSpace(body.ArtifactToken)
	pend, ok := s.peekPendingUpload(token)
	if !ok || pend.RunID != runID || pend.NodeID != node.ID || time.Now().UTC().After(pend.ExpiresAt) {
		writeErr(w, http.StatusBadRequest, "invalid or expired artifact_token")
		return
	}
	if pend.Mode == "multipart" {
		if err := s.cfg.S3.CompleteMultipartUpload(r.Context(), pend.ObjectKey, pend.UploadID, body.Parts); err != nil {
			// Retain pending entry so client can retry commit or cleanly invoke /abort.
			writeErr(w, http.StatusBadGateway, err.Error())
			return
		}
	}
	sha := strings.ToLower(strings.TrimSpace(body.SHA256))
	if sha == "" {
		sha = pend.SHA256
	}
	sz := body.SizeBytes
	if sz <= 0 {
		sz = pend.ExpectedSZ
	}
	art, err := s.store.CreateArtifact(r.Context(), domain.Artifact{
		ProjectID:      pend.ProjectID,
		RunID:          runID,
		Kind:           pend.Kind,
		Filename:       pend.Filename,
		MediaType:      pend.MediaType,
		SizeBytes:      sz,
		SHA256:         sha,
		RelPath:        pend.ObjectKey,
		StorageBackend: "s3",
		ObjectKey:      pend.ObjectKey,
	})
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	s.deletePendingUpload(token)
	writeJSON(w, http.StatusCreated, art)
}

func (s *Server) handleNodeAbortArtifact(w http.ResponseWriter, r *http.Request, node domain.Node) {
	if s.cfg.S3 == nil {
		writeErr(w, http.StatusServiceUnavailable, "object storage not configured")
		return
	}
	runID, _, ok := s.requireOwnedRun(w, r, node)
	if !ok {
		return
	}
	var body struct {
		ArtifactToken string `json:"artifact_token"`
	}
	if err := decodeJSON(r, &body); err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	token := strings.TrimSpace(body.ArtifactToken)
	pend, ok := s.popOwnedPendingUpload(token, runID, node.ID)
	if ok && pend.Mode == "multipart" && pend.UploadID != "" {
		_ = s.cfg.S3.AbortMultipartUpload(r.Context(), pend.ObjectKey, pend.UploadID)
	}
	writeJSON(w, http.StatusOK, map[string]any{"aborted": true})
}

func (s *Server) recordPendingUpload(token string, u pendingUpload) bool {
	s.uploadMu.Lock()
	now := time.Now().UTC()
	var expiredMultipart []pendingUpload
	for k, v := range s.uploads {
		if now.After(v.ExpiresAt) {
			if v.Mode == "multipart" && v.UploadID != "" {
				expiredMultipart = append(expiredMultipart, v)
			}
			delete(s.uploads, k)
		}
	}
	if len(s.uploads) >= maxPendingUploads {
		s.uploadMu.Unlock()
		return false
	}
	s.uploads[token] = u
	s.uploadMu.Unlock()

	if s.cfg.S3 != nil && len(expiredMultipart) > 0 {
		go func(items []pendingUpload) {
			ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
			defer cancel()
			for _, item := range items {
				_ = s.cfg.S3.AbortMultipartUpload(ctx, item.ObjectKey, item.UploadID)
			}
		}(expiredMultipart)
	}
	return true
}

func (s *Server) peekPendingUpload(token string) (pendingUpload, bool) {
	s.uploadMu.Lock()
	defer s.uploadMu.Unlock()
	u, ok := s.uploads[token]
	return u, ok
}

func (s *Server) deletePendingUpload(token string) {
	s.uploadMu.Lock()
	defer s.uploadMu.Unlock()
	delete(s.uploads, token)
}

func (s *Server) popOwnedPendingUpload(token, runID, nodeID string) (pendingUpload, bool) {
	s.uploadMu.Lock()
	defer s.uploadMu.Unlock()
	u, ok := s.uploads[token]
	if ok && u.RunID == runID && u.NodeID == nodeID {
		delete(s.uploads, token)
		return u, true
	}
	return pendingUpload{}, false
}

func (s *Server) handleNodeCompleteRun(w http.ResponseWriter, r *http.Request, node domain.Node) {
	var body struct {
		Status       domain.RunStatus            `json:"status"`
		ExitCode     int                         `json:"exit_code"`
		Summary      string                      `json:"summary"`
		BaseSHA      string                      `json:"base_sha"`
		CommitSHA    string                      `json:"commit_sha"`
		MergedSHA    string                      `json:"merged_sha"`
		RepoURL      string                      `json:"repo_url"`
		MemoryMD     string                      `json:"memory_md"`
		DocsSnapshot json.RawMessage             `json:"docs_snapshot"`
		Metrics      json.RawMessage             `json:"metrics"`
		OutputJSON   json.RawMessage             `json:"output_json"`
		PlanDraft    json.RawMessage             `json:"plan_draft"`
		Build        *store.CreateBuildInput     `json:"build"`
		Lessons      []store.CreateLessonInput   `json:"lessons"`
		Proposals    []store.CreateProposalInput `json:"proposals"`
	}
	if err := decodeJSON(r, &body); err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	if body.Status == "" {
		body.Status = domain.RunSucceeded
	}
	err := s.store.CompleteRun(r.Context(), r.PathValue("id"), node.ID, store.CompleteRunInput{
		Status:       body.Status,
		ExitCode:     body.ExitCode,
		Summary:      body.Summary,
		BaseSHA:      body.BaseSHA,
		CommitSHA:    body.CommitSHA,
		MergedSHA:    body.MergedSHA,
		RepoURL:      body.RepoURL,
		MemoryMD:     body.MemoryMD,
		DocsSnapshot: body.DocsSnapshot,
		Metrics:      body.Metrics,
		OutputJSON:   body.OutputJSON,
		PlanDraft:    body.PlanDraft,
		BuildInput:   body.Build,
		Lessons:      body.Lessons,
		Proposals:    body.Proposals,
	})
	if errors.Is(err, store.ErrNotFound) {
		writeErr(w, http.StatusNotFound, "run not found")
		return
	}
	if errors.Is(err, store.ErrConflict) {
		writeErr(w, http.StatusConflict, err.Error())
		return
	}
	if err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"ok": true})
}

func (s *Server) handleNodeListProposals(w http.ResponseWriter, r *http.Request, _ domain.Node) {
	props, err := s.store.ListEvolutionProposals(r.Context(), strings.TrimSpace(r.URL.Query().Get("project_id")))
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"proposals": props})
}

// ---------- Playable Godot 3D Web Handlers ----------

func (s *Server) handlePlayRedirect(w http.ResponseWriter, r *http.Request) {
	http.Redirect(w, r, "/play/"+r.PathValue("ticket")+"/", http.StatusTemporaryRedirect)
}

func (s *Server) handlePlayFile(w http.ResponseWriter, r *http.Request) {
	art, err := s.store.ResolvePlayTicket(r.Context(), r.PathValue("ticket"))
	if err != nil {
		http.Error(w, "play link expired or invalid", http.StatusNotFound)
		return
	}
	zipPath := filepath.Join(s.cfg.ArtifactDir, filepath.FromSlash(art.RelPath))
	play.ServeZipFile(w, r, zipPath, r.PathValue("path"))
}

// ---------- Helpers ----------

func decodeJSON(r *http.Request, dst any) error {
	dec := json.NewDecoder(io.LimitReader(r.Body, 4<<20))
	if err := dec.Decode(dst); err != nil {
		return fmt.Errorf("invalid JSON body: %w", err)
	}
	return nil
}

func writeJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(v)
}

func writeErr(w http.ResponseWriter, status int, msg string) {
	writeJSON(w, status, map[string]string{"error": msg})
}

func safePathWithin(baseDir, target string) (string, error) {
	baseAbs, err := filepath.Abs(filepath.Clean(baseDir))
	if err != nil {
		return "", err
	}
	targetAbs, err := filepath.Abs(filepath.Clean(target))
	if err != nil {
		return "", err
	}
	rel, err := filepath.Rel(baseAbs, targetAbs)
	if err != nil || rel == ".." || strings.HasPrefix(rel, ".."+string(filepath.Separator)) {
		return "", errors.New("path escapes artifact root")
	}
	return targetAbs, nil
}

func sanitizeArtifactFilename(raw string) string {
	s := strings.TrimSpace(raw)
	s = strings.ReplaceAll(s, `\`, "/")
	base := filepath.Base(s)
	if base == "" || base == "." || base == ".." || base == "/" || strings.ContainsAny(base, "\r\n\x00") {
		return ""
	}
	return base
}

func sanitizeHexPrefix(raw string, maxLen int) string {
	var b strings.Builder
	for _, r := range strings.ToLower(strings.TrimSpace(raw)) {
		if (r >= '0' && r <= '9') || (r >= 'a' && r <= 'f') {
			b.WriteRune(r)
			if b.Len() >= maxLen {
				break
			}
		}
	}
	return b.String()
}

func isSafeInlineMediaType(mt string) bool {
	base := strings.ToLower(strings.TrimSpace(strings.Split(mt, ";")[0]))
	switch base {
	case "image/png", "image/jpeg", "image/webp", "image/gif",
		"video/mp4", "video/webm",
		"audio/mpeg", "audio/ogg", "audio/wav", "audio/mp4":
		return true
	default:
		return false
	}
}

func isSafeExternalURL(raw string) bool {
	u, err := url.Parse(strings.TrimSpace(raw))
	if err != nil || u.Host == "" {
		return false
	}
	if strings.EqualFold(u.Scheme, "https") {
		return true
	}
	if strings.EqualFold(u.Scheme, "http") {
		h := strings.ToLower(u.Hostname())
		return h == "127.0.0.1" || h == "localhost"
	}
	return false
}
