# Smitharness

**AI 原生、多模态、可进化的游戏开发 Agent。**

制作人在控制台制定游戏目标、审核里程碑计划并在线试玩或下载原生构建；轻量级控制面服务器负责状态机调度、量化评分卡与构建托管；算力节点上的 Smitharness Agent 负责观察项目、拆解计划、调度多种外部协作 Agent CLI（已内置 Codex CLI、Qoder CN CLI、Antigravity CLI 与 Claude Code CLI）协同制作本地 AI 3D 动捕、AI 音乐拟音、UI 与多引擎游戏代码（支持自研 AI Native 引擎 Smitharness Engine、Godot 4 与 Unreal Engine 5.9），通过每款游戏独立的 Git 仓库与合并队列持续迭代，并基于项目记忆、技能优化与回归评测持续进化。

[产品官网](https://smitharness.agentrib.com/) · [控制台](https://smitharness.agentrib.com/console/) · [研发文档中心](docs/README.md) · [系统架构 (C4)](docs/architecture.md) · [领域类图](docs/domain-class-diagram.md) · [数据模型 (ER)](docs/data-model.md) · [ADR 决策记录](docs/adr/README.md) · [功能规格与验收 (Specs)](docs/specs/README.md) · [上线标准 (RRC)](docs/release-readiness.md) · [部署手册](docs/deployment.md)

## 仓库结构

| 目录 | 技术栈 | 职责 |
| --- | --- | --- |
| [`site/`](site/) | 静态 HTML / CSS | 对外产品展示官网（`https://smitharness.agentrib.com/`），纯静态、不对外暴露运行态数据 |
| [`console/`](console/) | Vite + React + TypeScript | 操作员登录后远程控制 Smitharness Agent、审批里程碑、在线试玩与查看进化面板（`/console/`） |
| [`server/`](server/) | Go 1.22+ + PostgreSQL | 低内存单二进制控制面：显式状态机、REST/SSE API、评分卡、签名试玩路由（`/play/`） |
| [`agent/`](agent/) | Python 3.12 | 算力节点 Smitharness Agent 极简内核、可扩展 Agent CLI 适配层、多引擎 `EngineAdapter`、Git 合并队列与 3D / 音效 / 引擎验证 Harness |
| [`engine/`](engine/) | TypeScript + Three.js + Rapier WASM + Vite | **Smitharness Engine**（`@smitharness/engine`）：2D + 3D + 2.5D 统一 AI 原生引擎、确定性无头仿真、声明式 UI、Semantic Inspector 与 CLI |
| [`skills/`](skills/) | 版本化 `SKILL.md` | 可发现、可评测、可回滚的跨引擎与引擎专属游戏研发技能库 |
| [`templates/`](templates/) | Godot 4 / Smitharness Engine / Unreal 5.9 | 起步模板：`godot-3d-starter/`、`smitharness-engine-starter/`（2D/3D/2.5D）与 `unreal-5-starter/`（OFPA + 官方 MCP + Git LFS） |
| [`deploy/`](deploy/) | systemd / Nginx / LaunchAgent | 服务器与算力节点部署及原子发布脚本 |

## 快速验证

```bash
# Go 控制面单元测试
cd server && go test -v -race ./...

# Python Agent 内核与端到端测试
cd agent && uv run pytest -v

# Smitharness Engine 类型检查、单元测试与构建
cd engine && pnpm typecheck && pnpm test && pnpm build

# 控制台类型检查与静态构建
cd console && pnpm typecheck && pnpm build
```
