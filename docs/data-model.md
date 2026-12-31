# Smitharness 数据模型与 ER 图（PostgreSQL）

> 本文档严格对应 `server/internal/store/migrations/0001_init.sql` 至 `0004_object_storage_and_platform_routing.sql`，定义控制面全部持久化实体、关系约束、关键索引及 JSONB 契约。

---

## 1. 完整实体关系图（Mermaid ER Diagram）

```mermaid
erDiagram
    nodes {
        text id PK "node_<16hex>"
        text name UK "算力节点名称"
        text token_hash "SHA-256 节点访问令牌哈希"
        timestamptz last_seen_at "最近心跳时间"
        jsonb capabilities "OS/引擎/媒体引擎/4大CLI状态与配额"
        timestamptz created_at
    }

    projects {
        text id PK "proj_<16hex>"
        text slug UK "URL 与仓库目录标识"
        text name "游戏显示名称"
        text description
        text repo_url "GitHub 远端地址"
        text repo_visibility "private | public (0002迁移)"
        text engine "godot | smitharness | unreal (0003迁移)"
        jsonb engine_config "引擎空间/特性配置，如 {space: '2d'|'2.5d'|'3d'} (0003迁移)"
        jsonb target_platforms "目标平台列表，如 ['web'] 或 ['win64','macos'] (0003迁移)"
        text default_branch "默认 main"
        text phase "concept|prototype|vertical_slice|production|polish|live"
        text main_sha "最新主干 commit SHA"
        boolean auto_create_repo
        boolean bootstrapped
        text memory_md ".smitharness/memory.md 快照"
        jsonb docs_snapshot "仓库核心产品与技术文档快照"
        timestamptz created_at
        timestamptz updated_at
    }

    milestones {
        text id PK "ms_<16hex>"
        text project_id FK "ON DELETE CASCADE"
        text title
        text phase
        text goal "制作人本阶段目标"
        jsonb ref_assets "参考素材列表"
        text status "draft|planning|awaiting_approval|active|verifying|ready_for_review|completed|archived"
        jsonb plan_draft "Planner 产出的待审批 DAG 草案"
        text planner_agent "codex|qoder-cn|antigravity|claude-code"
        timestamptz created_at
        timestamptz updated_at
    }

    tasks {
        text id PK "task_<16hex>"
        text project_id FK "ON DELETE CASCADE"
        text milestone_id FK "可空(按需verify); ON DELETE CASCADE"
        integer sequence "DAG 展示顺序; 998=按需verify"
        text title
        text kind "bootstrap|plan|execute|verify|reflect"
        text discipline "product|tech|blender_3d|audio|ui|engine_dev|godot_dev|qa"
        text agent "codex|qoder-cn|antigravity|claude-code"
        text required_platform "可选原生平台路由约束，如 macos|win64|linux|android|ios (0004迁移)"
        text instructions
        jsonb acceptance_criteria "string[]"
        jsonb depends_on "task_id[]"
        text status "pending|queued|claimed|running|verifying|merged|succeeded|failed|blocked|cancelled"
        text base_sha
        text commit_sha
        text merged_sha
        integer attempt_count
        integer max_attempts
        text error_summary
        jsonb payload
        timestamptz created_at
        timestamptz updated_at
    }

    task_events {
        bigserial id PK
        text task_id FK "ON DELETE CASCADE"
        text from_status
        text to_status
        text reason "状态变更审计原因"
        timestamptz created_at
    }

    runs {
        text id PK "run_<16hex>"
        text task_id FK "ON DELETE CASCADE"
        text node_id FK "ON DELETE CASCADE"
        integer attempt "第 N 次执行尝试"
        text status "running|succeeded|failed|timed_out|cancelled"
        timestamptz lease_until "租约到期时间(心跳续期)"
        timestamptz started_at
        timestamptz finished_at
        bigint duration_ms
        integer exit_code
        text summary
        jsonb metrics "duration_ms / tool_calls / changed_files"
        jsonb output_json
    }

    run_events {
        bigserial id PK
        text run_id FK "ON DELETE CASCADE"
        text kind "system|agent|tool|harness|diagnostic|error|result"
        text message
        jsonb data
        timestamptz created_at
    }

    artifacts {
        text id PK "art_<16hex>"
        text project_id FK "ON DELETE CASCADE"
        text run_id FK "ON DELETE SET NULL"
        text build_id "逻辑关联构建 ID"
        text kind "web_build|preview_3d|anim_sheet|screenshot|audio|spectrogram|doc|trace"
        text filename
        text media_type
        bigint size_bytes
        text sha256
        text rel_path "服务器磁盘相对路径(不对外返回)"
        text storage_backend "local | s3 (0004迁移)"
        text external_key "S3/Garage 对象键 (0004迁移)"
        text external_url "外置对象只读地址 (0004迁移)"
        timestamptz created_at
    }

    builds {
        text id PK "bld_<16hex>"
        text project_id FK "ON DELETE CASCADE"
        text milestone_id FK "ON DELETE SET NULL"
        text run_id FK "ON DELETE SET NULL"
        text git_sha
        text web_artifact_id FK "ON DELETE SET NULL"
        jsonb deliverables "多平台原生构建交付物列表 (0003迁移)"
        jsonb scorecard "工程5维(100分) + aesthetic_review"
        jsonb previews "截屏/四视图/8帧表/音频/频谱索引"
        double overall_score
        boolean passed
        integer producer_rating "1..5 制作人试玩打分"
        text producer_notes
        timestamptz created_at
    }

    play_tickets {
        text token PK "32位随机签名令牌"
        text build_id FK "ON DELETE CASCADE"
        timestamptz expires_at "默认2小时过期"
        timestamptz created_at
    }

    lessons {
        text id PK "les_<16hex>"
        text project_id FK "ON DELETE CASCADE"
        text discipline
        text agent
        text symptom
        text root_cause
        text resolution
        text check_rule
        timestamptz created_at
    }

    evolution_proposals {
        text id PK "prop_<16hex>"
        text project_id FK "可空(全局技能); ON DELETE CASCADE"
        text skill_name
        integer from_version
        integer to_version
        text rationale
        text diff_patch
        jsonb eval_summary "冒烟结构检查与回归结果"
        text status "pending|approved|rejected|rolled_back"
        timestamptz created_at
        timestamptz updated_at
    }

    projects ||--o{ milestones : "has"
    projects ||--o{ tasks : "owns"
    projects ||--o{ artifacts : "stores"
    projects ||--o{ builds : "publishes"
    projects ||--o{ lessons : "distills"
    projects ||--o{ evolution_proposals : "proposes"

    milestones ||--o{ tasks : "groups DAG"
    milestones |o--o{ builds : "verifies"

    tasks ||--o{ task_events : "audits"
    tasks ||--o{ runs : "attempts"
    nodes ||--o{ runs : "executes"

    runs ||--o{ run_events : "streams"
    runs |o--o{ artifacts : "uploads"
    runs |o--o{ builds : "produces"

    artifacts |o--o{ builds : "web_artifact_id"
    builds ||--o{ play_tickets : "issues"
```

---

## 2. 核心索引与并发调度设计

| 表名 | 索引名 | 字段组合 | 设计意图 |
| :--- | :--- | :--- | :--- |
| `milestones` | `idx_milestones_project` | `(project_id, created_at DESC)` | 控制台按项目倒序加载最新里程碑 |
| `tasks` | `idx_tasks_milestone` | `(milestone_id, sequence ASC)` | 里程碑任务列表按拓扑序号稳定渲染 |
| `tasks` | `idx_tasks_status` | `(status, created_at ASC)` | 节点 `ClaimTask` 结合 `FOR UPDATE SKIP LOCKED` 无锁竞争认领队首 `queued` 任务 |
| `runs` | `idx_runs_lease` | `(status, lease_until)` | 后台租约回收扫描器高效检出超时失联的 `running` 任务并自动重试 |
| `run_events` | `idx_run_events_run` | `(run_id, id ASC)` | SSE `/runs/{id}/stream` 按 `after_id` 游标增量拉取轨迹事件 |
| `play_tickets` | `idx_play_tickets_expires` | `(expires_at)` | 快速过滤与定期清理已过期的试玩签名票据 |
| `evolution_proposals` | `idx_evolution_status` | `(status, created_at DESC)` | 控制台与算力节点筛选待审批/已生效技能进化提案 |

---

## 3. 关键 JSONB 字段契约

### 3.1 `nodes.capabilities`

```json
{
  "os": "darwin",
  "arch": "arm64",
  "agent_version": "2.0.0",
  "brain_provider": "cli:codex",
  "godot_version": "4.8.stable.official",
  "blender_version": "Blender 5.3.1",
  "chrome_ready": true,
  "github_ready": true,
  "media_engines": {
    "ace_step": true,
    "tangoflux": true,
    "mflux": true,
    "hunyuan3d_mlx": true,
    "motion_library": true,
    "ogg_audio": true
  },
  "agents": {
    "codex": { "installed": true, "account": "signed_in", "version": "codex-cli ...", "quotas": [] },
    "qoder-cn": { "installed": true, "account": "signed_in", "version": "..." },
    "antigravity": { "installed": true, "account": "signed_in", "version": "..." },
    "claude-code": { "installed": true, "account": "signed_in", "version": "..." }
  }
}
```

### 3.2 `builds.scorecard`

```json
{
  "overall_score": 100.0,
  "passed": true,
  "dimensions": {
    "godot_3d": { "score": 25.0, "max": 25, "detail": { "import_ok": true, "tests_ok": true, "errors": [] } },
    "web_export": { "score": 20.0, "max": 20, "detail": { "passed": true, "bundle_mb": 12.63 } },
    "webgl_qa": { "score": 25.0, "max": 25, "detail": { "canvas_found": true, "canvas_non_blank": true, "console_errors": [] } },
    "blender_pbr": { "score": 15.0, "max": 15, "count": 11, "passed_count": 11, "items": [] },
    "audio_dsp": { "score": 15.0, "max": 15, "count": 15, "passed_count": 15, "items": [] }
  },
  "aesthetic_review": {
    "enabled": true,
    "overall_score": 86.0,
    "passed": true,
    "summary": "...",
    "dimensions": {
      "visual_world": { "score": 21.5, "max": 25, "notes": "..." },
      "character_motion": { "score": 22.0, "max": 25, "notes": "..." },
      "audio_quality": { "score": 21.0, "max": 25, "notes": "..." },
      "ui_clarity": { "score": 21.5, "max": 25, "notes": "..." }
    },
    "defects": []
  }
}
```

---

## 4. 数据库迁移规范

1. 所有表结构演进均以顺序递增 SQL 文件置于 `server/internal/store/migrations/`（`0001_init.sql`、`0002_project_visibility.sql`、`0003_multi_engine.sql`、`0004_object_storage_and_platform_routing.sql`），服务启动时自动按 `schema_migrations` 版本幂等执行。
2. 禁止在生产环境中直接修改历史迁移脚本；新增列必须提供安全默认值（`NOT NULL DEFAULT ...`）或可空声明，保证滚动升级零中断。
3. 所有状态枚举变更必须同步更新 `server/internal/domain/models.go`、`server/internal/statemachine/transitions.go` 及对应单元测试。
