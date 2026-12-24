# ADR-001: AI 原生极简内核 + 双一级子 Agent 策略

## 背景
旧版 Smitharness 将业务角色（`art/audio/develop/producer`）硬编码进通用工作流调度器，用大量布尔标志位表达任务类型，且同时注册了 16 个 CLI 却只有 Codex 拥有浏览器 QA 能力。

## 决策
1. **极简内核 + 确定性 Harness**：借鉴 `Agent-Learning-Hub` 实践，将 Smitharness Agent（Python 3.12）收敛为清晰的 `Observe → Plan → Act/Delegate → Verify → Reflect` 循环；所有可确定性验证的工作（Git 合并队列、Blender PBR 校验、音频响度校验、Godot 无头测试、WebGL 导出与 Chrome 实测）全部固化在 Harness 工具中。
2. **双模式 Brain**：默认 `CLIBrain` 直接复用已登录的 Codex CLI / Qoder CN CLI，零额外 API Key 即可启动；预留 `OpenAICompatibleBrain` 标准接口以支持后续直连 LLM API。
3. **深度优先于广度**：首期仅提供 **Codex CLI** 与 **Qoder CN CLI** 两个一级适配子 Agent，并向两者平等提供 `smitharness-tool` 校验工具与版本化技能包。
