# ADR-001: AI 原生极简内核 + 四大一级子 Agent 平等适配策略

- **状态**：`Accepted`（2026-12-25 修订：扩展至 4 款一级子 Agent）
- **日期**：2026-12-24（修订：2026-12-25）
- **关联模块**：`agent/smitharness/kernel/`、`agent/smitharness/subagents/`、`server/internal/domain/models.go`

---

## 1. 背景与问题

旧版原型系统将游戏业务角色（`art` / `audio` / `develop` / `producer`）硬编码进通用任务调度状态机，以大量布尔标志位表达任务分支，同时宽泛接入十余个参差不齐的 CLI 导致只有单一 CLI 真正跑通浏览器 QA 与资产校验，系统复杂度失控且极难排障。

## 2. 决策驱动因素

- 保持 Agent 内核极简、透明、全过程可追溯，符合 `AGENTS.md` 核心工程原则。
- 确定性质量保障必须由代码门禁承担，绝不依赖提示词口头承诺。
- 多厂商 Agent CLI 出现时段额度限制或模型专长差异时，平台必须支持无痛切换与平等调用全部工具链。

## 3. 备选方案

1. **重型多角色编排框架（LangGraph / CrewAI 式多 Agent 网状对话）**：抽象层级厚、状态隐式、难以用 Git 事务做硬门禁回滚。
2. **极简内核 + 确定性 Harness + 深度适配一级子 Agent（选定）**：内核仅保留 5 步线性闭环，把一切可验证工程固化进 `smitharness-tool` / `smitharness-media`，对外只深度维护少量一级 CLI 适配器。

## 4. 最终决策

1. **极简 5 步内核**：`SmitharnessAgent`（Python 3.12）仅维护 `Observe → Plan → Act/Delegate → Verify → Reflect` 透明主循环，按显式 `TaskKind`（`bootstrap` / `plan` / `execute` / `verify` / `reflect`）与 `Discipline`（`product` / `tech` / `blender_3d` / `audio` / `ui` / `godot_dev` / `qa`）分发。
2. **双模式 Brain 协议**：定义极简 `Brain.complete_json()` 协议——默认 `CLIBrain` 直接以只读模式复用已登录的一级 CLI（零额外 API Key 启动）；预留 `OpenAICompatibleBrain` 随时支持直连标准 Chat Completions API。
3. **四大一级子 Agent 平等支持**：深度适配 **Codex CLI (`codex`)**、**Qoder CN CLI (`qoder-cn`，含订阅套餐模型自动识别)**、**Antigravity CLI (`antigravity` / `agy`)** 与 **Claude Code CLI (`claude-code` / `claude`，含自动注入本地 Blender MCP)**。所有适配器统一复用 `sanitized_env()`（剥离 `SMITHARNESS_*` 密钥并自动继承 OS 系统代理且放行 `localhost`）与 `run_streaming_cli()` 实时推送结构化事件；向全部 4 个子 Agent 平等开放 `smitharness-tool`、`smitharness-media` 与版本化 `skills/`。

## 5. 影响与权衡

### 正面收益
- 单个子 Agent 触发 5 小时/周配额上限时，制作人可直接在控制台切换至其余已登录子 Agent 继续研发，工具链与验证标准零差异。
- 每次调用的 stdin 提示词、工具命令、stderr 诊断与最终结果全部落入 `run_events` 与本地 `.jsonl` Trace，可完整复现排障。

### 负面成本与缓解措施
- 各 CLI 的 JSON 流事件格式各异 → 通过 `SubagentAdapter` 协议封装在各自独立模块内（`codex.py` / `qoder_cn.py` / `antigravity.py` / `claude_code.py`），并配 `smitharness-agent ping-agents` 统一连通性探活。

## 6. 落地验证与关联代码

- 内核与 Brain：[loop.py](../../agent/smitharness/kernel/loop.py)、[brain.py](../../agent/smitharness/kernel/brain.py)
- 适配器集合：[subagents/](../../agent/smitharness/subagents/)
- 自动化测试：`agent/tests/test_agent_e2e.py`（含代理脱敏与假 Agent 端到端闭环测试）
