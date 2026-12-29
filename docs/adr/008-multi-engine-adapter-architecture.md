# ADR-008: 多引擎适配架构（Godot 4 / Smitharness Engine / Unreal Engine 5.9+）与异构节点能力调度

- **状态**：`Accepted`
- **日期**：2026-12-29
- **决策者**：Smitharness 核心研发
- **关联模块**：`server/internal/domain/`、`server/internal/store/`、`agent/smitharness/engines/`、`agent/smitharness/kernel/`、`console/src/`

---

## 1. 背景与问题（Context）

Smitharness 早期版本深度绑定了 Godot 4 3D WebGL 单一引擎：`Discipline` 硬编码了 `godot_dev`、`NodeCapabilities` 仅上报 `godot_version`、`ClaimNextTask` 无条件按 FIFO 认领队列任务、`repo.py`/`blender_pbr.py`/`audio_dsp.py`/`loop.py`/`scorecard.py` 均直接假定 `game/project.godot` 存在。

随着业务演进，平台需要同时覆盖三类截然不同但高度互补的游戏生产需求：
1. **Smitharness Engine（`smitharness`）**：自研 2D/3D/2.5D 统一 AI 原生引擎，追求最高一次通过率、白盒语义 QA 与极速 Web 原生即点即玩；
2. **Godot 4（`godot`）**：成熟开源通用独立游戏引擎与单线程 WebGL 2.0 交付；
3. **Unreal Engine 5.9+（`unreal`）**：高品质多平台原生游戏（Win64/macOS/Linux/Android/iOS），利用 UE 5.8/5.9 官方 MCP + Python Scripting + 无头 `RunUAT` 打包，不做 Web。

同时放弃商业许可门槛较高的 Unity。若继续在业务循环与状态机中堆砌 `if engine == ...` 分支，内核很快会退化为难以维护的紧耦合代码。

## 2. 决策驱动因素（Decision Drivers）

- **保持极简内核原则（ADR-001）**：主循环仍为 `Observe → Plan → Act/Delegate → Verify → Reflect`，引擎差异必须完全封装在 `EngineAdapter` 插件边界内。
- **零停机向后兼容**：既有 Godot 项目、历史 `godot_dev` 经验/基准数据、旧版算力节点心跳不能因升级中断。
- **异构算力池精准调度**：不同算力节点安装的引擎与目标平台 SDK 不同（例如 Mac 节点跑 Godot/Smitharness Engine，Windows GPU 节点跑 UE 5.9），控制面不能把任务派发给缺少对应引擎的节点。
- **1.6 GiB VPS 内存与磁盘保护**：控制面仅存储轻量元数据与 Web 构建 ZIP；未来 UE 原生大产物通过 `deliverables` 抽象外置存储。

## 3. 备选方案（Considered Options）

1. **按引擎拆分多套独立控制面与 Agent 进程**：部署运维复杂度成倍增加，跨项目进化记忆与 Agent 基准割裂。
2. **在 `loop.py` 中直接分支判断各引擎逻辑**：破坏内核极简性，新增引擎需改动 10+ 处散落文件。
3. **显式 `EngineID` + `EngineAdapter` 注册表 + 节点能力匹配调度（选定）**：控制面只管理引擎标识、目标平台与能力匹配，Agent 通过统一 `EngineAdapter` 协议封装模板、技能、校验、导出与 QA 差异。

## 4. 最终决策（Decision）

1. **项目显式引擎契约**：
   - `projects` 表新增 `engine`（`godot | smitharness | unreal`，默认 `godot`）、`engine_config`（JSONB）与 `target_platforms`（JSONB，默认 `["web"]`）。
   - `builds` 表新增 `deliverables`（JSONB），兼容 Web 构建（`web_artifact_id`）与未来多端原生安装包交付。
2. **学科去硬编码与兼容**：
   - 引入通用学科 `engine_dev` 作为跨引擎玩法/核心系统开发学科；永久保留 `godot_dev` 为合法值以向后兼容既有数据。
3. **异构算力节点能力匹配（`ClaimNextTask`）**：
   - `NodeCapabilities` 扩展 `engines: map[EngineID]EngineCapability`（记录 `available`、`version`、`platforms`、`mcp_ready`）。
   - 需执行引擎门禁/初始化/验收的任务（`bootstrap` / `verify` / `engine_dev` / `godot_dev` / `ui` / `tech` / `qa`），仅允许宣称支持该项目 `engine` 的节点认领（旧节点若未上报 `engines` 但上报了 `godot_version`，自动回退匹配 `godot`）。
4. **Agent 侧统一 `EngineAdapter` 抽象（`agent/smitharness/engines/`）**：
   - 统一封装：`probe()`、`template_name`、`project_marker`、`workspace_mode`（`worktree` vs `persistent`，为重型 UE 缓存复用预留）、`skills_for_discipline()`、`prompt_rules()`、`verify_project()`、`export_build()`、`run_runtime_qa()`。
   - 资产校验工具（`blender_pbr.py`、`audio_dsp.py`）改为通过 `detect_repo_engine()` 自动解析镜像路径，Godot 专属 `.import` 循环检查收敛至 `GodotEngineAdapter` 语义边界。
5. **分期实施边界**：
   - 本期（`SPEC-004`）完成多引擎底座、Godot 回归与 Smitharness Engine 完整端到端闭环，并落齐 `unreal` 的模型、数据库、探活与持久化工作区接口；
   - UE 5.9 的完整 `RunUAT` 打包、官方 MCP 自动注入及 R2/S3 对象存储直传在 `SPEC-005` 专项落地。

## 5. 影响与权衡（Consequences）

### 正面收益
- 新增任何游戏引擎无需修改状态机与控制面主逻辑，只需注册新的 `EngineAdapter`、起步模板与技能集。
- 多引擎算力池可安全混部，杜绝未装引擎的节点抢单导致无意义失败。

### 负面成本与缓解措施
- `ClaimNextTask` 引入按节点能力过滤逻辑 → 通过小批量扫描 + `FOR UPDATE SKIP LOCKED` 与纯函数 `NodeSupportsEngine()` 保持 SQL 简洁、事务毫秒级完成，并配完整单元测试。
- `Scorecard` 维度需跨引擎统一 → `compute_scorecard()` 保留 `godot`/`export` 旧参数别名与向后兼容结构，同时输出规范化引擎维度。

## 6. 落地验证与关联代码（Verification & Links）

- 控制面：`server/internal/domain/models.go`、`server/internal/store/store.go`、`server/internal/store/migrations/0003_project_engine.sql`
- Agent 适配层：`agent/smitharness/engines/`、`agent/smitharness/kernel/loop.py`
- 控制台：`console/src/pages/ProjectsDirectoryPage.tsx`、`console/src/pages/NodePage.tsx`
- 关联 Spec：[SPEC-004](../specs/004-multi-engine-and-smitharness-engine.md)
