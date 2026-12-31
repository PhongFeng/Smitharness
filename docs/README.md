# Smitharness 研发文档中心

本目录是 Smitharness 平台的单一权威工程文档源，覆盖系统架构、领域模型、数据模型、架构决策记录（ADR）、复杂功能需求/设计/验收规格（Specs）以及上线与运维手册。

## 导航地图

| 分类 | 文档 | 说明 |
| :--- | :--- | :--- |
| **产品与术语** | [愿景、定位与术语表](vision.md) | 产品定位与核心概念统一定义 |
| **架构与模型（Mermaid）** | [系统架构设计（C4 / 状态机 / 时序图）](architecture.md) | C4 L1–L3 架构视图、Milestone/Task 状态机与端到端闭环时序 |
| | [领域与核心模块类图](domain-class-diagram.md) | Go 领域模型、Python Agent 内核与 Harness/多模态引擎 Mermaid 类图 |
| | [数据模型与 ER 图](data-model.md) | PostgreSQL 12 张核心表 ER 图、索引策略、JSONB 契约与迁移规范 |
| **架构决策记录（ADR）** | [ADR 目录与索引](adr/README.md) | ADR-001 至 ADR-010 完整技术决策与权衡记录（含多引擎、Smitharness Engine、UE 5.9 + S3） |
| | [ADR 标准模板](adr/000-template.md) | 新增重大架构决策的 MADR 标准写作模板 |
| **复杂功能规格与验收（Specs）** | [Specs 流程与索引](specs/README.md) | 复杂功能触发门槛、需求→设计→验收研发生命周期与索引 |
| | [Feature Spec 标准模板](specs/000-feature-spec-template.md) | 需求（FR/NFR）、技术设计、失败模式与验收矩阵一体化模板 |
| | [SPEC-001：里程碑 DAG 与 Merge Queue](specs/001-milestone-dag-and-merge-queue.md) | 状态机调度、租约认领、Worktree 合并队列与 `wip` 现场保底 |
| | [SPEC-002：本地多模态资产引擎](specs/002-local-multimodal-asset-pipeline.md) | `smitharness-media`（ACE-Step / TangoFlux / mflux / Hunyuan3D / BVH）与门禁 |
| | [SPEC-003：Scorecard v2 与持续进化](specs/003-scorecard-v2-playtest-and-evolution.md) | 双轨评分卡、签名 WebGL 试玩分发与版本化技能进化回滚 |
| | [SPEC-004：多引擎架构与 Smitharness Engine](specs/004-multi-engine-and-smitharness-engine.md) | `EngineAdapter` 抽象、自研 2D/2.5D/3D AI 原生引擎、确定性仿真与语义 QA |
| | [SPEC-005：Unreal Engine 5.9 原生打包与官方 MCP](specs/005-unreal-5-9-native-packaging-and-mcp.md) | UE 5.9 多平台原生打包、按需官方 MCP、持久化热缓存与 S3/Garage 预签名直传直下 |
| **质量与部署** | [上线就绪标准（RRC）](release-readiness.md) | Scorecard v2 量化门禁与美学评审标准 |
| | [部署与运维手册](deployment.md) | VPS 控制面与 Apple Silicon 算力节点安装、配置与验收 |

## 研发协作约定

1. 任何跨层/跨模块复杂功能，在编码前先基于 [SPEC-000](specs/000-feature-spec-template.md) 建立规格文档并明确验收矩阵（`AC-01..N`）。
2. 涉及长期架构权衡、协议演进或新增外部重型依赖时，必须基于 [ADR-000](adr/000-template.md) 新增或修订 ADR。
3. 变更数据库迁移、状态机或核心类接口后，须同步刷新 [系统架构设计](architecture.md)、[领域类图](domain-class-diagram.md) 与 [数据模型 ER 图](data-model.md)，并执行 `go test -v -race ./...`、`pytest`、`engine`（`pnpm typecheck && pnpm test && pnpm build`）与 `console`（`pnpm typecheck && pnpm build`）全量验证。
