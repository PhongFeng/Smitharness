# Smitharness 愿景、定位与术语表

## 产品定位

**Smitharness 是面向 Godot 3D 游戏的 AI 原生、多模态、可进化开发 Agent。**

- 制作人在 [控制台](https://smitharness.agentrib.com/console/) 制定里程碑目标、审核计划、试玩 3D 构建并提交反馈。
- 控制面服务器负责状态机、租约、量化评分卡与安全试玩分发。
- 算力节点上的 Smitharness Agent 负责观察仓库、拆解任务、调度 **Codex CLI** 与 **Qoder CN CLI**，协同 **Blender 4.5 LTS**（PBR 3D 模型与动画）、**Python DSP**（代码生成音效）与 **Godot 4**（3D 场景与 UI/HUD），以每款游戏独立的 Git 仓库持续迭代并持续进化。

## 统一术语表

| 术语 | 含义 |
| --- | --- |
| **节点（Node）** | 运行 Smitharness Agent 的算力机器（如 `mac-mini-m5pro`）。 |
| **游戏项目（Project）** | 一款独立的 Godot 3D 游戏，对应一个独立的 GitHub 仓库（内含文档、3D 美术、音效、UI、代码与进化记忆）。 |
| **里程碑（Milestone）** | 游戏研发周期中的一个可验收阶段（`concept` / `prototype` / `vertical_slice` / `production` / `polish` / `live`）。 |
| **任务（Task）** | 里程碑 DAG 中的原子工作单元，具备显式类型（`bootstrap` / `plan` / `execute` / `verify` / `reflect`）与学科归属。 |
| **尝试（Run）** | 任务的一次具体执行记录，包含租约、耗时、结构化 SSE Trace 与产物。 |
| **构建（Build）** | 里程碑产出的一份可试玩 Godot 3D Web 构建包及其多模态预览。 |
| **评分卡（Scorecard）** | 基于确定性 Harness 校验得出的 0–100 量化质量报告，覆盖 Godot、Web 导出、Chrome WebGL、Blender PBR 与音频 DSP。 |
| **技能（Skill）** | 版本化的 `SKILL.md` 领域操作规范，可基于实战经验提出优化补丁、评测并一键回滚。 |
