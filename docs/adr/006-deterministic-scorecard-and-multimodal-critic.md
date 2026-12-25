# ADR-006: 确定性硬门禁 Scorecard 与独立多模态美学评审双轨架构

- **状态**：`Accepted`
- **日期**：2026-12-25
- **关联模块**：`agent/smitharness/evolution/scorecard.py`、`agent/smitharness/evolution/critic.py`、`agent/smitharness/harness/blender_pbr.py`、`agent/smitharness/harness/audio_dsp.py`、`console/src/pages/BuildsPlaytestPage.tsx`

---

## 1. 背景与问题

单靠工程指标（能编译、无报错、有贴图、无削波）可以拿到 100/100，但仍可能漏放「音频像电子蜂鸣器」「跑步手臂僵直举过头顶」「场景由方块粗拼」等肉眼/人耳可辨的**感知美学缺陷**；反之，若将主观 LLM 美学评分直接硬绑定到构建成败门禁，又会因模型波动或 CLI 额度不足导致完全健康的工程构建被误杀。

## 2. 决策驱动因素

- 工程可靠性必须 100% 由确定性代码决定，且支持在任何 CLI 额度耗尽时「零 LLM 消耗」一键完成构建与验收。
- 动画与音频的真实质感必须先转化为可供人眼与多模态模型直接审计的**可视化证据**（8 帧动作表、波形+频谱图、4 视角带贴图转盘图）。
- 美学缺陷需结构化归因到具体学科与文件名，自动喂给下一轮 `Reflect` 与里程碑迭代。

## 3. 备选方案

1. **纯工程指标（无美学评审）**：无法主动识别粗糙几何、违和动作或机械合成音效。
2. **将 LLM 美学分直接并入硬门禁总分**：存在评分抖动与额度阻塞风险，违背「确定性工作留在 Harness」原则。
3. **双轨制 Scorecard v2：100 分确定性工程硬门禁 + 独立多模态美学评审（选定）**。

## 4. 最终决策

1. **轨道一：确定性工程 Scorecard（0–100 分硬门禁）**：
   - `godot_3d`（25 分）：无头导入 + `test_runner.tscn` 全通过 + 零退出资源泄漏。
   - `web_export`（20 分）：单线程 WebGL 2.0 导出成功且包体 ≤ 35 MB。
   - `webgl_qa`（25 分）：无头 Chrome 真实运行 `.smitharness/qa_script.json`，零 Console/Page Error，画布非纯色且阶段间像素变化达标。
   - `blender_pbr`（15 分）：GLB 面数/UV/PBR/蒙皮/双目录 SHA-256 同步校验，强制生成 **带 Albedo 贴图的 2×2 四视图** 与 **4×2 8 帧动作联系表**（上排 3/4 视角、下排正侧视角）。
   - `audio_dsp`（15 分）：原生支持 `.ogg` 与 `.wav` 双格式校验、响度/零削波/动态范围/频谱质心/双目录同步，并自动渲染 **640×240 波形+频谱图 PNG**。
2. **轨道二：独立多模态美学评审器（`aesthetic_review`，4×25=100 分参考评审）**：
   - 在常规里程碑 `verify` 末尾（步骤 5/5），以独立只读艺术总监提示词评审 WebGL 实机截屏、3D 四视图、8 帧动作表与音频频谱/声学指标，输出 `visual_world` / `character_motion` / `audio_quality` / `ui_clarity` 评分及结构化 `defects[]`（含 `discipline` / `severity` / `asset` / `issue` / `fix`）。
   - 若评审过程遇额度/超时异常，优雅降级记录 `skipped_reason`，**绝不误杀已通过 100 分硬门禁的工程构建**。
3. **按需零额度快速验证通道（`POST /api/v1/projects/{id}/verify`，`sequence=998`）**：
   - 自动跳过 Step 5 LLM 美学评审，纯确定性完成全套导出、Chrome 实机回归与预览上传，保障在任何配额冷却期都能随时验收并发布试玩链接。

## 5. 影响与权衡

### 正面收益
- 8 帧动作表在实测中立即暴露并帮助修复了 CMU 光学动捕 T-pose 与目标 A-pose 静止姿态夹角导致的倒立/折臂问题；频谱图立即暴露并帮助修复了 BGM 循环尾部的 1.5s 静音空隙。
- 控制台 `BuildsPlaytestPage` 同时呈现工程 Scorecard、多模态美学评分与全部视觉/音频证据，制作人审验效率大幅提升。

### 负面成本与缓解措施
- 每次验证上传产物增多（截屏 + 四视图 + 8 帧表 + 频谱图） → 服务端单文件 128 MiB 上限与轻量 PNG/OGG 压缩保持上传耗时在秒级，且列表音频样本按需截断展示。

## 6. 落地验证与关联代码

- Scorecard v2 与 Critic：[scorecard.py](../../agent/smitharness/evolution/scorecard.py)、[critic.py](../../agent/smitharness/evolution/critic.py)
- 8 帧表与频谱图生成器：[blender_pbr.py](../../agent/smitharness/harness/blender_pbr.py)、[audio_dsp.py](../../agent/smitharness/harness/audio_dsp.py)
- 单元测试：`agent/tests/test_agent_e2e.py::test_scorecard_v2_aesthetic_critic_and_media_helpers`
