# Smitharness 架构文档

## 定位

Smitharness 是一个 **AI 原生、多模态、可进化的游戏开发 Agent**。

- **官网（`https://smitharness.agentrib.com/`）**：纯静态对外产品展示页，不对外暴露节点、项目或构建运行数据。
- **控制台（`https://smitharness.agentrib.com/console/`）**：Vite + React + TypeScript 静态应用，未登录直接展示登录页；操作员登录后通过服务器控制算力节点上的 Smitharness Agent，完成里程碑规划审批、实时日志追踪、在线试玩、结构化反馈与技能进化审批。
- **控制面服务器（`server/` · Go + PostgreSQL）**：低内存单二进制，负责显式状态机（`Milestone`、`Task`）、任务租约、构建评分卡、多模态产物索引与签名试玩路由 `/play/{ticket}/`。
- **Smitharness Agent（`agent/` · Python 3.12）**：常驻算力节点，以极简 `Observe → Plan → Act/Delegate → Verify → Reflect` 内核调度多种协作 Agent CLI（已内置 Codex CLI、Qoder CN CLI、Antigravity CLI 与 Claude Code CLI），运行确定性生产与验证 Harness（当前优先 Godot 4 3D + Blender PBR + Python DSP 音效 + Chrome WebGL QA），通过每款游戏独立的 Git 仓库与自动合并队列持续演进。

## 为什么是 AI 原生极简内核 + Harness Engineering

借鉴 `Agent-Learning-Hub` 的现代 Agent 工程范式：

1. **确定性工程留在 Harness**：Git Worktree 隔离与合并队列、Blender `.glb` PBR/UV/面数校验与四视角渲染、WAV 零削波/响度校验、Godot 无头测试与 WebGL 导出、Chrome WebGL 实测截图，均由确定性代码执行，不依赖 Agent 口头宣称完成。
2. **判断与创作交给极简 Agent Loop**：默认 `CLIBrain` 直接复用已登录的 Codex / Qoder CN / Antigravity / Claude Code CLI，零额外密钥即可驱动规划与复盘；同时预留标准 `OpenAICompatibleBrain` 接口，支持随时切换直连 LLM API。
3. **深度适配一级子 Agent 而非泛化堆砌**：深度适配 **Codex CLI**、**Qoder CN CLI**、**Antigravity CLI (`agy`)** 和 **Claude Code CLI (`claude`)**，并向它们平等开放全部 `smitharness-tool` 校验命令与版本化技能库（`skills/`）。
4. **可进化闭环受 Git 版本管控**：项目记忆（`.smitharness/memory.md`）、经验库（`.smitharness/lessons.jsonl`）、构建评分卡（`.smitharness/evals/*.json`）和进化后的项目技能（`.smitharness/skills/`）全部提交到游戏仓库 `main`，支持回归评估与一键回滚。
