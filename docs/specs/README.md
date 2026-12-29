# Smitharness 复杂功能需求、设计与验收规范（Feature Specs / RFCs）

本目录沉淀 Smitharness 平台复杂功能的**标准化需求（PRD）、技术设计（Design）与量化验收标准（Acceptance）**，确保跨模块、跨语言（Go / Python / TypeScript）的复杂改动在写第一行代码前先对齐边界，在合入主干前具备可复现的验收证据。

---

## 1. 触发门槛：何时必须编写 Feature Spec？

满足以下**任意一条**的改动，必须在 `docs/specs/NNN-<slug>.md` 建立规格文档并评审通过后再进入编码：

1. **跨层联动**：同时涉及控制面（`server/`）、算力节点（`agent/`）与控制台（`console/`）中任意两层以上的协议变更；
2. **数据与状态机演进**：新增 PostgreSQL 迁移文件、修改 `TaskStatus` / `MilestoneStatus` 转移表或变更 `Scorecard` 结构；
3. **新增外部依赖或重型引擎**：接入新的一级子 Agent CLI、新游戏引擎模板或新的本地/云端多模态模型；
4. **影响核心质量门禁与安全边界**：变更鉴权策略、试玩分发、Git Merge Queue 行为或任何 Harness 验收阈值。

> 注：如果某项设计涉及不可逆或长期的架构权衡，还须同步在 [`docs/adr/`](../adr/README.md) 中新增或更新对应的 ADR。

---

## 2. 复杂功能研发生命周期

```mermaid
flowchart LR
    A["1. 需求立项 (FR / NFR / Non-Goals)"] --> B["2. 技术设计 (Mermaid / API / 失败模式)"]
    B --> C{"涉及长期架构权衡?"}
    C -- "是" --> D["同步编写 ADR"]
    C -- "否" --> E["3. 规格评审 (Approved)"]
    D --> E
    E --> F["4. 分步实现 (server / agent / console)"]
    F --> G["5. 自动化门禁 (go test + pytest + pnpm build)"]
    G --> H["6. 实机验收与核销 (AC 矩阵 100% 勾选)"]
    H --> I["7. 状态更新为 Verified 并同步架构/ER 文档"]
```

---

## 3. 规格文档索引

| 编号 | 功能名称 | 状态 | 关联 ADR | 覆盖模块 |
| :--- | :--- | :--- | :--- | :--- |
| [SPEC-000](000-feature-spec-template.md) | 复杂功能需求、设计与验收一体化模板 | `Template` | — | 全栈通用标准模板 |
| [SPEC-001](001-milestone-dag-and-merge-queue.md) | 里程碑 DAG 调度、Worktree 合并队列与失败恢复 | `Verified` | [ADR-003](../adr/003-per-game-git-merge-queue.md), [ADR-004](../adr/004-explicit-state-machine-and-lease-scheduling.md) | `server/` · `agent/gitops/` · `console/` |
| [SPEC-002](002-local-multimodal-asset-pipeline.md) | 本地多模态资产生产引擎与可视化硬门禁（`smitharness-media`） | `Verified` | [ADR-002](../adr/002-godot-3d-web-compatibility.md), [ADR-005](../adr/005-local-ephemeral-multimodal-media-engines.md) | `agent/harness/` · `skills/` · `deploy/` |
| [SPEC-003](003-scorecard-v2-playtest-and-evolution.md) | Scorecard v2 双轨评测、签名试玩分发与持续进化闭环 | `Verified` | [ADR-006](../adr/006-deterministic-scorecard-and-multimodal-critic.md), [ADR-007](../adr/007-git-versioned-evolution-and-safe-skill-rollback.md) | `server/play/` · `agent/evolution/` · `console/` |
| [SPEC-004](004-multi-engine-and-smitharness-engine.md) | 多引擎适配架构与 Smitharness Engine（2D/3D/2.5D AI 原生引擎） | `Verified` | [ADR-008](../adr/008-multi-engine-adapter-architecture.md), [ADR-009](../adr/009-smitharness-engine-2d-3d-ai-native.md) | `server/` · `engine/` · `agent/` · `console/` · `templates/` · `skills/` |
| [SPEC-005](005-unreal-5-9-native-mcp-and-object-storage.md) | Unreal Engine 5.9 多平台原生打包、官方 MCP 混合管线与外置对象存储 | `Implemented` | [ADR-008](../adr/008-multi-engine-adapter-architecture.md), [ADR-010](../adr/010-unreal-5-9-mcp-persistent-workspace-and-object-storage.md) | `server/` · `agent/` · `console/` · `templates/` · `skills/` · `deploy/` |
