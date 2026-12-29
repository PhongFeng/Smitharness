# SPEC-004: 多引擎适配架构与 Smitharness Engine（2D/3D/2.5D AI 原生引擎）

- **状态**：`Verified`
- **负责人**：Smitharness 核心研发
- **创建 / 更新日期**：2026-12-29
- **关联 ADR**：[ADR-008](../adr/008-multi-engine-adapter-architecture.md), [ADR-009](../adr/009-smitharness-engine-2d-3d-ai-native.md)
- **影响范围**：`server/` | `engine/` | `agent/` | `console/` | `templates/` | `skills/` | `.github/`

---

## Part A · 需求规格（Requirements）

### 1. 背景与问题陈述
Smitharness 早期仅支持 Godot 4 3D WebGL 引擎，无法按项目特性在「自研 AI 原生轻量 2D/3D 引擎」「成熟开源 Godot 4」与「高品质多平台原生 Unreal 5.9+」之间灵活选择；同时 Godot 的黑盒 WASM Canvas、`.import` 隐藏元数据与重型导出包体限制了 AI 自动迭代效率与 Web 即点即玩体验。

### 2. 目标与量化成功指标（Goals & Metrics）
- **多引擎零回归**：现有 Godot 4 项目全部测试（`go test -v -race ./...`、`pytest`、`pnpm build`）100% 通过，旧节点与历史 `godot_dev` 数据无缝兼容。
- **Smitharness Engine 完整闭环**：`engine/` 通过严格 TypeScript 类型检查与 Vitest 套件（覆盖 2D/3D Rapier WASM 物理、确定性双次比特一致回放、静态链接器与 Inspector 快照），且起步模板完整跑通 `check -> test -> build` 并产出 `< 15 MB` 可玩 `web-build.zip`。
- **白盒语义 QA 能力**：Chrome Playwright QA 支持 `click_ui`、`assert_state`、`debug_screenshot`（碰撞体线框叠加图）与 `inject_state`。
- **UE 5.9 可扩展插槽就绪**：控制面、`EngineAdapter` 注册表、节点能力模型与控制台均就绪 `unreal` 一级枚举与探活接口。

### 3. 明确非目标（Non-Goals / Out of Scope）
- **不接入 Unity**（因商业授权费用策略明确排除）。
- **UE 5.9 实机打包（`RunUAT BuildCookRun`）、官方 MCP 注入与 S3/R2 大产物直传**不在本期交付，留待 `SPEC-005` 联动 Windows GPU 节点落地。
- **不做重型可视化桌面编辑器**：Smitharness Engine 的创作界面是 AI Agent + 控制台在线试玩 + Semantic Inspector。

### 4. 功能性需求（Functional Requirements）

| 编号 | 需求描述 | 优先级 | 触发方 |
| :--- | :--- | :--- | :--- |
| `FR-01` | 项目创建支持指定 `engine`（`godot \| smitharness \| unreal`）、`engine_config`（如 `space: 2d\|3d\|2.5d`）与 `target_platforms` | P0 | 制作人 / 控制台 |
| `FR-02` | 控制面 `ClaimNextTask` 按项目 `engine` 与节点 `capabilities.engines` 精准匹配认领，兼容未升级旧节点的 `godot_version` 回退 | P0 | 控制面 / 算力节点 |
| `FR-03` | `Discipline` 新增跨引擎通用学科 `engine_dev`，向后兼容既有 `godot_dev` | P0 | 控制面 / Agent / 控制台 |
| `FR-04` | 新增 `engine/`（`@smitharness/engine`），实现 2D/3D/2.5D 统一确定性 ECS、Zod Schema、Rapier2D/3D WASM 物理、封装 Three.js 渲染与 Debug 碰撞体叠加 | P0 | 游戏项目 / Agent |
| `FR-05` | `engine/` 提供声明式 DOM UI 渲染器（`*.ui.json` + `data-ui-id`）、WebAudio/NullAudio 总线与 `window.__SMITHARNESS_ENGINE__` 语义观测口 | P0 | 运行时 / QA |
| `FR-06` | `engine/` 提供 `smitharness-engine` CLI：`check`、`test`（输出 `SMITHARNESS_TESTS_JSON`）、`build`（输出 `web-build.zip`）、`introspect` | P0 | Agent / 子 Agent CLI |
| `FR-07` | `agent/` 抽出 `EngineAdapter` 注册表（`godot`、`smitharness`、`unreal`），解除内核、资产门禁、Scorecard 与 Critic 对 Godot 的硬编码 | P0 | Agent 内核 |
| `FR-08` | `web_qa.py` 与 `/play/{ticket}/` 扩展支持 `.glb`/`.wgsl`/`.ktx2` MIME 以及 `click_ui`、`assert_state`、`debug_screenshot`、`inject_state` | P0 | 验证 Harness / 控制面 |
| `FR-09` | 提供 `templates/smitharness-engine-starter/` 与 `skills/smitharness-engine-{core,ui,qa}/SKILL.md`，四大一级子 Agent 平等可用 | P0 | Bootstrap / 子 Agent |
| `FR-10` | 控制台支持建项选择引擎与空间模式、项目卡片展示引擎徽章、节点页展示多引擎能力、构建页兼容多交付产物展示 | P1 | 制作人 / 控制台 |

### 5. 非功能性需求（Non-Functional Requirements）

| 编号 | 维度 | 硬性指标 / 约束 |
| :--- | :--- | :--- |
| `NFR-01` | 资源边界 | Go 控制面单二进制常驻内存增量 < 2 MiB，不引入外部运行时依赖 |
| `NFR-02` | 多 Agent 平等性 | `smitharness-engine` CLI 与 `skills/smitharness-engine-*` 对 `codex`、`qoder-cn`、`antigravity`、`claude-code` 同等开放 |
| `NFR-03` | 安全与隔离 | `/play/{ticket}/` 维持严格路径穿越校验与 CSP 沙箱；引擎运行期不访问父级控制台 Token |
| `NFR-04` | 确定性与可回滚 | 相同种子 + 相同输入在 `engine` 无头仿真中产生比特一致状态；SQL 迁移向前兼容 |

---

## Part B · 技术设计（Technical Design）

### 6. 核心流程与交互图（Mermaid）

```mermaid
sequenceDiagram
    actor Producer as 制作人 (Console)
    participant Server as Control Plane (Go + PG)
    participant Agent as Compute Node Agent
    participant Adapter as EngineAdapter (smitharness / godot)
    participant EngineCLI as smitharness-engine CLI

    Producer->>Server: POST /api/v1/projects {engine: "smitharness", engine_config: {space: "3d"}}
    Server-->>Agent: Claim bootstrap / execute / verify (匹配 node.capabilities.engines)
    Agent->>Adapter: get_engine_adapter(project.engine)
    Adapter->>EngineCLI: smitharness-engine introspect (注入 Prompt Schema)
    Agent->>Agent: 委派子 Agent CLI 在 Worktree 编写纯文本 World/Prefab/UI/Systems
    Adapter->>EngineCLI: smitharness-engine check & test (静态链接 + 无头物理断言)
    Adapter->>EngineCLI: smitharness-engine build (产出 web-build.zip)
    Adapter->>Adapter: Chrome Web QA (click_ui + assert_state + debug_screenshot)
    Agent->>Server: 上传 web-build.zip + 截图/调试图 + Scorecard
    Producer->>Server: /play/{ticket}/ 在线试玩并提交反馈 -> Reflect
```

### 7. 接口、CLI 与数据契约
- **SQL 迁移**：`server/internal/store/migrations/0003_project_engine.sql` 新增 `projects.{engine, engine_config, target_platforms}` 与 `builds.deliverables`。
- **HTTP API**：
  - `POST /api/v1/projects`：新增可选字段 `engine`（默认 `godot`）、`engine_config`（JSON）、`target_platforms`（默认按引擎推导）。
  - `POST /api/v1/node/heartbeat`：`capabilities.engines` 上报 `map[string]EngineCapability`。
- **CLI 契约**：
  - `smitharness-engine check --repo .`（退出码 0/1，JSON 输出诊断列表）
  - `smitharness-engine test --repo .`（退出码 0/1，打印 `SMITHARNESS_TESTS_JSON:{...}`）
  - `smitharness-engine build --repo . --out <dir>`（退出码 0/1，产出 `web-build.zip` 与 JSON 摘要）
  - `smitharness-engine introspect`（退出码 0，输出组件/UI/QA Schema 摘要 JSON）
  - `smitharness-tool engine-verify --repo . [--engine auto]` & `engine-qa`

### 8. 失败模式、降级与恢复策略（Failure Modes）

| 故障场景 | 预期行为 | 恢复路径 |
| :--- | :--- | :--- |
| 节点未安装项目所需引擎 | `ClaimNextTask` 跳过该任务，不误认领 | 等待支持该引擎的在线节点认领 |
| 旧版 Agent 未上报 `capabilities.engines` | `NodeSupportsEngine()` 自动按 `godot_version` 判定支持 `godot` | 零停机升级节点 Agent |
| 静态链接器发现断链资产/缺 GLB 动画名/Schema 错 | `check` 返回精确文件路径与错误码，门禁拒收合并 | 子 Agent 或人工按诊断 JSON 修复后重试 |
| 仿真出现 `NaN` 坐标或未释放资源 | `World.tick()` / `dispose()` 立即抛错令测试失败 | 修复物理/系统逻辑后重跑无头测试 |

### 9. 部署与回滚方案
1. SQL 迁移 `0003_project_engine.sql` 全部使用 `ADD COLUMN IF NOT EXISTS ... DEFAULT ...`，支持在线滚动升级。
2. 发布顺序：先升级 `server` → 再构建 `engine/` 与升级算力节点 `agent` → 最后发布 `console`。
3. 回滚：旧代码忽略新增列，必要时可直接回退二进制与静态控制台产物。

---

## Part C · 验收规范（Acceptance & Verification）

### 10. 需求—验收追踪矩阵（Acceptance Matrix）

| 验收项 | 对应需求 | 测试层级 | 验证步骤与断言标准 | 状态 |
| :--- | :--- | :--- | :--- | :--- |
| `AC-01` | `FR-01, FR-03` | `go test` | 校验 `EngineID`、`DisciplineEngineDev`/`DisciplineGodotDev` 枚举与默认值合法（Ubuntu Go 1.22.2 `-race` 实跑通过） | [x] |
| `AC-02` | `FR-02` | `go test` | 单元测试覆盖 `NodeSupportsEngine()`（多引擎匹配 + 旧节点 `godot_version` 回退，Ubuntu Go 1.22.2 `-race` 实跑通过） | [x] |
| `AC-03` | `FR-08` | `go test` | `zipfs_test.go` 验证 `.glb`、`.wgsl`、`.wasm` 响应头与路径穿越拦截（Ubuntu Go 1.22.2 `-race` 实跑通过） | [x] |
| `AC-04` | `FR-04` | `vitest` | 2D 与 3D Rapier WASM 物理仿真测试 + 双次运行确定性比特一致验证 | [x] |
| `AC-05` | `FR-05` | `vitest` | 声明式 UI 树校验、Inspector `snapshot()`、`injectState()` 与 `setDebugMode()` 测试 | [x] |
| `AC-06` | `FR-06, FR-09` | 端到端 CLI | 对 `templates/smitharness-engine-starter` 实测 `check -> test -> build`，验证 `SMITHARNESS_TESTS_JSON` 与 `web-build.zip`（实测 1.45 MB） | [x] |
| `AC-07` | `FR-07, FR-08` | `pytest` | 既有 Godot 全量单测与新增 `SmitharnessEngineAdapter` 生命周期/Scorecard 测试全绿（`mac-mini` Python 3.12 实跑 14 passed） | [x] |
| `AC-08` | `FR-10` | `pnpm build` | `console/` TypeScript 严格检查与 Vite 生产构建通过 | [x] |
| `AC-09` | `NFR-01..04` | CI 回归 | `server-go`、`engine-ts`、`agent-python`、`console-web` CI 流水线配置就绪 | [x] |

### 11. 完成定义（Definition of Done · DoD）
- [x] 所有代码遵循 `AGENTS.md`（无硬编码业务角色、确定性工作全部在 Harness/CLI）。
- [x] `go test -v -race ./...`、`pytest -v`、`engine` (`typecheck + test + build`)、`console` (`typecheck + build`) 全部通过。
- [x] 关联 ADR、Spec、README 与 CI 配置全部同步更新。
