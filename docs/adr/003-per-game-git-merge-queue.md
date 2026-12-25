# ADR-003: 每款游戏独立 Git 仓库、Worktree 合并队列与失败现场保底

- **状态**：`Accepted`（2026-12-25 修订：补充非门禁失败自动保存 `wip/<task_id>` 恢复分支与 Planner 防死锁约束）
- **日期**：2026-12-24（修订：2026-12-25）
- **关联模块**：`agent/smitharness/gitops/merge_queue.py`、`agent/smitharness/gitops/repo.py`、`agent/smitharness/kernel/loop.py`

---

## 1. 背景与问题

一款游戏在真实研发流程中横跨策划文档、技术契约、3D 模型、音效、UI 与引擎代码，需要数周乃至数月持续迭代并与人类工程师通过标准 Git 交接。如果把多个游戏混放在单仓库或让多个任务直接在主工作区覆写文件，会产生严重的脏工作区冲突、不可追溯的半成品提交以及长任务中断后成果彻底丢失的风险。

## 2. 决策驱动因素

- 每款游戏的全部研发产物与进化记忆必须能够作为独立资产完整交付、克隆与回滚。
- 合并到 `main` 的每一次提交都必须是干净、线性且已通过学科硬门禁的可运行版本。
- 当子 Agent 因时段额度耗尽或超时异常退出时，已完成 90%+ 的工作不能被 Worktree 清理销毁。

## 3. 备选方案

1. **单仓库多目录 + 直接在主分支写文件**：跨项目污染严重，失败改动会破坏主干导致后续任务连环报错。
2. **每款游戏独立 Git 仓库 + 隔离 Worktree + 串行 Merge Queue（选定）**。

## 4. 最终决策

1. **一游戏一仓库标准目录契约**：支持控制台配置 `private` / `public` 可见性并由节点自动调用 GitHub API 建仓与 SSH 推送，统一包含 `docs/product/`、`docs/tech/`、`art/`、`audio/`、`ui/`、`game/` 与 `.smitharness/`（`memory.md`、`lessons.jsonl`、`evals/`、`skills/`、`qa_script.json`）。
2. **隔离 Worktree + 项目级串行 Merge Queue**：
   - 每个 `execute` / `verify` / `reflect` Run 在独立路径 `worktrees/<slug>/<run_id>` 切出 `smitharness/<run_id>` 分支执行。
   - 仅当学科硬门禁（Blender PBR / Audio DSP / Godot 无头测试）100% 通过后，才获取项目级互斥锁执行 `git add -A && commit` → `rebase main` → `checkout main && merge --ff-only` → `git push origin main`。
3. **非门禁失败自动保底（`wip/<task_id>`）**：当子 Agent 返回非零退出码（如 CLI 配额耗尽、网络断开、超时）时，在清理 Worktree 之前自动调用 `MergeQueue.save_wip_branch()` 将未合并改动提交到局部恢复分支 `wip/<task_id>` 并在任务摘要中返回具体分支与 SHA，避免长任务心血丢失。
4. **Planner 防并行破坏性迁移死锁约束**：当上游多个资产任务替换既有文件契约（例如 `.wav → .ogg` 或骨骼重定向）时，要求 Planner 将下游 `godot_dev` 集成任务串行连接，避免并行任务在全局无头测试门禁上互相阻塞。

## 5. 影响与权衡

### 正面收益
- `main` 始终保持线性、可回滚、全量测试通过的黄金历史，人类开发者随时可 `git clone` 接管或并行提交 PR。
- 结合 `repo_visibility` 迁移（`0002_project_visibility.sql`），既支持商业项目私有托管，也支持公开演示仓库一键发布。

### 负面成本与缓解措施
- 并行修改同一文件可能产生 rebase 冲突 → Merge Queue 在 rebase 冲突时自动 `rebase --abort` 并清晰报错退回，不破坏主干；同时通过合理拆分里程碑 DAG 的学科边界最小化文件重叠。

## 6. 落地验证与关联代码

- Merge Queue 实现：[merge_queue.py](../../agent/smitharness/gitops/merge_queue.py)
- 自动建仓与模板初始化：[repo.py](../../agent/smitharness/gitops/repo.py)
- 端到端单元测试：`agent/tests/test_agent_e2e.py::test_full_mock_agent_lifecycle_with_git_merge_queue`
