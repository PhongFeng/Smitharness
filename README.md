# Smitharness

**AI 原生、多模态、可进化的 Godot 3D 游戏开发 Agent。**

制作人在控制台制定游戏目标、审核里程碑计划并在线试玩 3D 构建；轻量级控制面服务器负责状态机调度、量化评分卡与构建托管；算力节点上的 Smitharness Agent 负责观察项目、拆解计划、调度 **Codex CLI** 与 **Qoder CN CLI** 协同制作（Godot 3D、Blender PBR 建模与动画、代码生成音效、UI/HUD），通过每款游戏独立的 Git 仓库与合并队列持续迭代，并基于项目记忆、技能优化与回归评测持续进化。

[产品官网](https://smitharness.agentrib.com/) · [控制台](https://smitharness.agentrib.com/console/) · [架构文档](docs/architecture.md) · [上线就绪标准 (RRC)](docs/release-readiness.md) · [部署手册](docs/deployment.md)

## 仓库结构

| 目录 | 技术栈 | 职责 |
| --- | --- | --- |
| [`site/`](site/) | 静态 HTML / CSS | 对外产品展示官网（`https://smitharness.agentrib.com/`） |
| [`console/`](console/) | Vite + React + TypeScript | 远程控制 Smitharness Agent、里程碑审批、3D Web 试玩与进化面板（`/console/`） |
| [`server/`](server/) | Go 1.22+ + PostgreSQL | 低内存单二进制控制面：显式状态机、REST/SSE API、评分卡、签名试玩路由（`/play/`） |
| [`agent/`](agent/) | Python 3.12 | 算力节点 Smitharness Agent 极简内核、Codex / Qoder CN 一级适配、Git 合并队列、Godot 3D / Blender PBR / 音频 / WebGL 验证 Harness |
| [`skills/`](skills/) | 版本化 `SKILL.md` | 可发现、可评测、可回滚的游戏工作室核心技能库 |
| [`templates/godot-3d-starter/`](templates/godot-3d-starter/) | Godot 4 (Compatibility 3D) | 新游戏起步模板：WebGL 3D 预设、主菜单/HUD/暂停/设置/存档、自动化测试骨架 |
| [`deploy/`](deploy/) | systemd / Nginx / LaunchAgent | 服务器与 macOS 算力节点部署及原子发布脚本 |

## 快速验证

```bash
# Go 控制面单元测试
cd server && go test -v -race ./...

# Python Agent 内核与假 Agent 端到端测试
cd agent && uv run pytest -v

# 控制台类型检查与静态构建
cd console && pnpm install --frozen-lockfile && pnpm typecheck && pnpm build
```
