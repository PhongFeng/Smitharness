# Godot 3D Web 上线就绪标准（Release Readiness Criteria · RRC）

Smitharness 采用 **Scorecard v2 双轨验收机制**：轨道一为 **100 分确定性工程硬门禁**（决定构建是否 `PASS`），轨道二为 **独立多模态美学评审（4×25 = 100 分参考评审）** 与制作人在线试玩签收。

## 一、确定性工程硬门禁（100 分，全项通过方为 `PASS`）

| 维度 | 权重 | 必要标准（自动确定性 Harness 校验） |
| :--- | :--- | :--- |
| **Godot 3D 技术与测试** | 25 | `Godot --headless --import` 零错误，`res://tests/test_runner.tscn` 全部用例通过，退出日志零 `resources still in use` / `ObjectDB leaked` 泄漏，渲染器锁定 `gl_compatibility` |
| **Web 导出与包体** | 20 | 单线程 WebGL 2.0 导出成功（含 `index.html` / `.wasm` / `.pck` / `.js`），ZIP 压缩包体积 **≤ 35 MB** |
| **Chrome WebGL 实测** | 25 | 无头 Chrome 真实加载并执行 `.smitharness/qa_script.json`，零 Console / Page Error，`<canvas>` 非纯色白/黑屏，各阶段交互帧间像素差达标并上传实机截屏 |
| **Blender 3D PBR 与骨骼动画** | 15 | 全部 `.glb` 满足面数预算（默认 ≤ 25,000 或 `.smitharness/asset_budgets.json` 覆盖）、含 `TEXCOORD_0` UV 与 `pbrMetallicRoughness`、蒙皮模型具备 `JOINTS_0`/`WEIGHTS_0`、`art/exports ↔ game/assets/models` SHA-256 字节同步，自动渲染带贴图 2×2 四视图及每段动作的 **4×2 8 帧动作联系表** |
| **音频 DSP 与频谱** | 15 | 支持 `.ogg`（Vorbis 无缝循环 BGM）与 `.wav`（44.1 kHz 16-bit Foley SFX），Peak `< -0.3 dBFS`（零削波）、RMS `> -45 dBFS`（非静音）、`audio/exports ↔ game/assets/audio` 字节同步，并自动渲染 640×240 波形+频谱图 PNG |

## 二、多模态美学评审与制作人签收

| 维度 | 权重 / 机制 | 评审内容与产出 |
| :--- | :--- | :--- |
| **独立多模态美学评审（Scorecard v2 Critic）** | `visual_world` / `character_motion` / `audio_quality` / `ui_clarity` 各 25 分（参考及格线 ≥ 75） | 常规里程碑 `verify` 自动评审 WebGL 实机截屏、3D 四视图、8 帧动作表与音频频谱/声学指标，输出结构化 `defects[]` 喂给下轮 `Reflect`；按需快速验证（`sequence=998`）自动跳过以实现零 LLM 额度消耗 |
| **制作人在线试玩签收** | 里程碑结项审批门禁 | 在 `/play/{ticket}/` 验证完整「开始 → 核心循环 → 暂停/设置 → 结算重开」闭环无软锁，提交 1–5 分评价与下轮改进意见，结项时自动清理遗留 `pending`/`queued` 任务 |
