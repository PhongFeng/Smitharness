# SPEC-001: 里程碑 DAG 调度、Worktree 合并队列与失败恢复

- **状态**：`Verified`
- **关联 ADR**：[ADR-003](../adr/003-per-game-git-merge-queue.md)、[ADR-004](../adr/004-explicit-state-machine-and-lease-scheduling.md)
- **覆盖模块**：`server/internal/statemachine/`、`server/internal/store/`、`agent/smitharness/gitops/merge_queue.py`、`agent/smitharness/kernel/loop.py`、`console/src/pages/MilestoneStudioPage.tsx`

---

## Part A · 需求规格（Requirements）

### 1. 背景与问题
多人/多学科游戏研发包含明确上下游依赖（策划/架构 → 3D/音频并行 → Godot 集成 → 整包验收）。若缺乏显式 DAG 调度、工作树隔离与失败恢复机制，会出现下游抢跑、脏工作区污染 `main`、并行破坏性迁移死锁，以及长任务临门一脚因额度耗尽而丢失全部代码的问题。

### 2. 目标与量化指标
- 任意任务失败或门禁拒收时，`main` 分支 100% 保持干净、线性、可编译状态。
- 里程碑审批后自动展开 DAG 并自动挂载末尾 `verify` 任务，无需制作人手工创建验收步骤。
- 节点宕机或断联后，失联任务在租约过期后自动回收重排，零人工修库介入。
- 非门禁失败（配额耗尽/超时/CLI 崩溃）100% 将未合并工作区改动保存至 `wip/<task_id>`。

### 3. 非目标
- 不支持跨游戏仓库的 Monorepo 联合事务提交。
- 不支持自动解决语义级 Git 合并冲突（冲突时安全退回并清晰暴露原因）。

### 4. 功能性需求

| 编号 | 需求描述 | 优先级 |
| :--- | :--- | :--- |
| `FR-01` | 制作人创建里程碑后自动入队 `plan` 任务；Planner 输出严格 JSON DAG 草案，进入 `awaiting_approval` 供控制台增删改任务与切换执行 Agent。 | P0 |
| `FR-02` | 批准里程碑后，服务端展开 DAG 依赖、自动同步推进 `projects.phase`，并自动在末尾追加依赖所有叶子任务的 `verify` 任务。 | P0 |
| `FR-03` | 节点通过 `FOR UPDATE SKIP LOCKED` 认领 `queued` 任务并获得租约，心跳每 15s 续期；任务达到终态（`merged`/`succeeded`）时事务自动解锁下游依赖已满足的 `pending` 任务为 `queued`。 | P0 |
| `FR-04` | 执行任务在独立 `git worktree` 运行；通过学科硬门禁后，由项目级串行 `MergeQueue` 执行 `commit → rebase main → ff-merge → push`。 | P0 |
| `FR-05` | 子 Agent 返回非零退出码（额度耗尽/超时等）时，清理工作树前自动保存 `wip/<task_id>` 分支并在任务错误摘要中附带恢复引用。 | P0 |
| `FR-06` | Planner 规则显式禁止生成冗余的浏览器导出/QA `execute` 任务，并在上游存在多个破坏旧契约的资产任务时，强制串行链式编排下游 `godot_dev` 集成任务以防并行门禁死锁。 | P1 |
| `FR-07` | 制作人在试玩反馈中勾选完成里程碑时（含通过按需验证产出的 Build），将里程碑标记为 `completed` 并自动取消该里程碑下遗留的 `pending`/`queued` 任务。 | P1 |

### 5. 非功能性需求
- `NFR-01`：控制面状态迁移必须通过纯函数转移表校验（`ValidateTaskTransition` / `ValidateMilestoneTransition`），禁止绕过状态机直接裸写状态。
- `NFR-02`：Go 服务端在 `1.6 GiB` 共享 VPS 上常驻内存 `< 30 MiB`（实测 `~2.1 MiB`）。
- `NFR-03`：所有状态变更写入 `task_events`，支持全链路审计。

---

## Part B · 技术设计（Technical Design）

### 6. 核心调度与合并流程

```mermaid
flowchart TD
    Q["Task queued"] -->|"POST /node/claim (SKIP LOCKED + Lease)"| R["Run running · create_worktree(main)"]
    R --> EXEC["Subagent CLI 执行学科任务"]
    EXEC -->|"exit_code != 0"| WIP["save_wip_branch -> wip/{task_id} · cleanup_worktree"]
    WIP --> FAIL["Task failed (可重试/可恢复)"]
    EXEC -->|"exit_code == 0"| GATE{"学科硬门禁 (Blender / Audio / Godot)"}
    GATE -->|"拒绝"| REJ["cleanup_worktree · Task failed (附精确报错)"]
    GATE -->|"通过"| MQ["MergeQueue Lock · commit -> rebase -> ff-merge -> push"]
    MQ -->|"成功"| MERGED["Task merged · 事务解锁下游 pending -> queued"]
    MQ -->|"Rebase 冲突"| ABORT["rebase --abort · Task failed"]
```

### 7. 核心接口与数据结构契约
- `POST /api/v1/projects/{id}/milestones`：创建里程碑并自动入队 `sequence=0, kind=plan` 任务。
- `POST /api/v1/milestones/{id}/approve`：校验 `tasks[]` 非空，展开 `depends_on` 为真实 `task_id`，追加末尾 `kind=verify` 任务，将无前置依赖任务置为 `queued`。
- `POST /api/v1/tasks/{id}/retry`：允许 `failed` / `blocked` / `cancelled` 任务重置为 `queued`（若为 `plan` 任务则同步将里程碑恢复至 `planning`）。
- `POST /api/v1/builds/{id}/feedback`：当 `complete_milestone=true` 且 `build.milestone_id` 为空（按需验证构建）时，自动回溯项目最新活跃里程碑完成结项并取消遗留 `pending`/`queued` 任务。

### 8. 失败模式与恢复矩阵

| 故障场景 | 系统行为 | 恢复方式 |
| :--- | :--- | :--- |
| 节点崩溃/断网 | `lease_until` 过期后后台扫描器标记 Run `timed_out`；未达 `max_attempts` 自动重排 `queued` | 节点重启后自动认领继续 |
| CLI 触发额度限制 | `save_wip_branch` 保留工作树至 `wip/<task_id>`，任务转 `failed` | 切换其他已登录子 Agent 或等待额度重置后重试 |
| 脏编辑器缓存导致 `merge --ff-only` 失败 | 返回 git 错误码，不破坏已推送远端 | 清理主仓库未跟踪缓存后重试任务 |
| 并行迁移导致测试门禁互锁 | 由 Planner 串行依赖约束前置预防；若发生则先让前置适配任务合入，再单点重试后置任务 | 控制台一键点击「重试」 |

---

## Part C · 验收规范（Acceptance Matrix）

| 验收项 | 对应需求 | 验证方式 | 断言标准 | 状态 |
| :--- | :--- | :--- | :--- | :--- |
| `AC-01` | `FR-01`, `FR-02` | `go test -v -race ./internal/statemachine/...` | 全量状态转移白名单与非法跳转拦截 100% 通过 | [x] |
| `AC-02` | `FR-03`, `FR-04` | `pytest -v agent/tests/test_agent_e2e.py::test_full_mock_agent_lifecycle_with_git_merge_queue` | 假 Agent 跑通 Bootstrap → Plan → Execute → Merge Queue → Verify → Reflect 全闭环 | [x] |
| `AC-03` | `FR-05` | 实机验证（铁人海岸 M5 Task 6 额度中断复盘 + `6afded6`） | 非零退出时正确生成 `wip/<task_id>` 且不污染 `main` | [x] |
| `AC-04` | `FR-07` | 线上实测（`afb05f5` + `bld_0d81763cbfad854a` 结项） | 按需验证 Build 勾选结项后 `ms_7780fc72d7d6cddd` 转 `completed`，遗留 `pending` 自动转 `cancelled` | [x] |
| `AC-05` | `NFR-01..03` | 生产 VPS 巡检 | `smitharness.service` 运行稳定、内存 `< 5 MiB`、`/healthz` 返回 `ok` | [x] |
