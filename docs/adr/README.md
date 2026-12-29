# Smitharness 架构决策记录（ADR · Architecture Decision Records）

本目录记录 Smitharness 所有影响系统架构边界、核心数据结构、多 Agent 调度、多模态生产管线、质量门禁与进化机制的关键技术决策。任何新增重大架构变更在合入 `main` 前，均须先补充或修订对应的 ADR。

## 决策索引

| 编号 | 标题 | 状态 | 生效日期 | 核心关键词 |
| :--- | :--- | :--- | :--- | :--- |
| [ADR-000](000-template.md) | ADR 标准模板（MADR） | `Template` | 2026-12-25 | 模板、选型权衡、验证标准 |
| [ADR-001](001-minimal-ai-native-kernel.md) | AI 原生极简内核 + 四大一级子 Agent 平等适配策略 | `Accepted` | 2026-12-24 *(2026-12-25 修订)* | 极简 Loop、CLIBrain、codex / qoder-cn / antigravity / claude-code |
| [ADR-002](002-godot-3d-web-compatibility.md) | Godot 4 3D + 单线程 WebGL 2.0 在线试玩优先与混合 Blender 管线 | `Accepted` | 2026-12-24 *(2026-12-25 修订)* | `gl_compatibility`、单线程 WASM、无头校验 + Blender MCP |
| [ADR-003](003-per-game-git-merge-queue.md) | 每款游戏独立 Git 仓库、Worktree 合并队列与失败现场保底 | `Accepted` | 2026-12-24 *(2026-12-25 修订)* | 独立仓库、串行 Merge Queue、`wip/<task_id>` |
| [ADR-004](004-explicit-state-machine-and-lease-scheduling.md) | 纯函数显式状态机、租约认领与低内存单二进制控制面 | `Accepted` | 2026-12-25 | 1.6 GiB VPS、纯函数转移表、`SKIP LOCKED`、Lease |
| [ADR-005](005-local-ephemeral-multimodal-media-engines.md) | Apple Silicon 隔离临时子进程本地 AI 多模态生产引擎架构 | `Accepted` | 2026-12-25 | ACE-Step 1.5、TangoFlux、mflux、Hunyuan3D-MLX、BVH、`media.lock` |
| [ADR-006](006-deterministic-scorecard-and-multimodal-critic.md) | 确定性硬门禁 Scorecard 与独立多模态美学评审双轨架构 | `Accepted` | 2026-12-25 | 100 分硬门禁、8 帧动作表、频谱图、Aesthetic Critic、零额度 Verify |
| [ADR-007](007-git-versioned-evolution-and-safe-skill-rollback.md) | Git 版本化项目记忆、结构化经验与可回滚技能进化机制 | `Accepted` | 2026-12-25 | `memory.md`、`lessons.jsonl`、`EvolutionProposal`、一键回滚 |
| [ADR-008](008-multi-engine-adapter-architecture.md) | 多引擎适配架构（Godot 4 / Smitharness Engine / Unreal Engine 5.9+）与异构节点能力调度 | `Accepted` | 2026-12-29 | `EngineID`、`EngineAdapter`、`engine_dev`、能力匹配调度 |
| [ADR-009](009-smitharness-engine-2d-3d-ai-native.md) | Smitharness Engine — 2D + 3D + 2.5D 统一 AI 原生游戏引擎架构 | `Accepted` | 2026-12-29 | `engine/`、2D+3D 统一 ECS、Rapier WASM、Semantic Inspector |
| [ADR-010](010-unreal-5-9-mcp-persistent-workspace-and-object-storage.md) | Unreal Engine 5.9 多平台原生打包、官方 MCP 混合管线与 S3/R2 外置对象存储 | `Accepted` | 2026-12-29 *(2026-12-30 落地)* | UE 5.9 MCP、`RunUAT`、持久化工作区、Git LFS、纯 Go SigV4 R2/S3 |

## 状态定义

- **`Proposed`**：提案评审中，尚未在主干落地。
- **`Accepted`**：已评审通过并在生产代码中生效。
- **`Deprecated`**：不再推荐，待替换。
- **`Superseded by ADR-NNN`**：已被新决策取代，保留历史脉络供审计。
