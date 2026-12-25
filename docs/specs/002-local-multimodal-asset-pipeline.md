# SPEC-002: 本地多模态资产生产引擎与可视化硬门禁（`smitharness-media`）

- **状态**：`Verified`
- **关联 ADR**：[ADR-002](../adr/002-godot-3d-web-compatibility.md)、[ADR-005](../adr/005-local-ephemeral-multimodal-media-engines.md)
- **覆盖模块**：`agent/smitharness/harness/cli_media.py`、`media_lock.py`、`media_audio.py`、`media_3d.py`、`motion_retarget.py`、`blender_pbr.py`、`audio_dsp.py`、`skills/procedural-audio/`、`skills/blender-pbr-asset/`

---

## Part A · 需求规格（Requirements）

### 1. 背景与问题
早期版本完全依赖程序化波形合成音频、纯脚本手写关键帧动画以及纯基础几何拼装场景，导致真实试玩出现三大体感短板：音乐/拟音单调刺耳、游泳与跑步动作生硬、场景缺乏有机曲面与 PBR 质感。需要引入**零额外云端推理成本**的本地开源 AI 多模态生产管线，并将肉眼/人耳质量转化为可自动审计的可视化门禁证据。

### 2. 目标与量化指标
- **音频质量**：支持 ACE-Step 1.5 无缝循环 `.ogg` BGM 与 TangoFlux 515M 真实拟音 `.wav`；零削波（Peak `< -0.3 dBFS`）、非静音（RMS `> -45 dBFS`）、BGM 循环尾部无明显静音空隙；全部生成 640×240 波形+频谱图。
- **3D 资产质量**：支持 `mflux` 概念图 → `Hunyuan3D-2.1-mlx` 双阶段 PBR 网格 → Blender 5.3 自动减面至 WebGL 预算（典型 `≤ 4,500 tris`）、中心落地 `Z=0`、紧凑 JPEG 纹理打包与带 Albedo 贴图的 2×2 四视图。
- **骨骼动画质量**：内置真实 CMU 光学动捕 + 生物力学 BVH 动作库，支持跨 T-pose/A-pose 自动对齐重定向与 30fps 重采样，并强制输出每个动画片段的 **4×2 8 帧动作联系表**（上排 3/4 视角、下排正侧视角）。
- **内存安全**：在 24 GB Apple Silicon 算力节点上，任何时刻最多运行 1 个重型 AI 推理子进程，结束后立刻 100% 释放内存。

### 3. 非目标
- 不在算力节点部署常驻 HTTP 模型推理守护进程。
- 不替代 Blender 手工/MCP 精修或 Godot 引擎内编程控制，而是作为平等工具向所有一级子 Agent 开放。

### 4. 功能性需求

| 编号 | 需求描述 | 优先级 |
| :--- | :--- | :--- |
| `FR-01` | 提供统一 CLI `smitharness-media status` 探测 6 项本地能力（`ace_step` / `tangoflux` / `mflux` / `hunyuan3d_mlx` / `motion_library` / `ogg_audio`）并在节点心跳中上报控制台展示。 | P0 |
| `FR-02` | `smitharness-media audio-music` 调用隔离 `audio-music` venv 内的 ACE-Step 1.5 生成加长原曲，自动裁切中段满能量主体并做 1.0s 等功率交叉淡化，输出 `.ogg`（Vorbis）、镜像至 `game/assets/audio/` 并渲染频谱图。 | P0 |
| `FR-03` | `smitharness-media audio-sfx` 调用隔离 `audio-sfx` venv 内的 TangoFlux 515M（MPS 强制 `float32`）生成 44.1 kHz 拟真 Foley `.wav`，执行去直流、静音裁剪、响度归一化与 `-1.0 dBFS` 峰限。 | P0 |
| `FR-04` | `smitharness-media concept-image` / `mesh-gen` / `mesh-optimize` 串联 `mflux`（Q4 FLUX.1-schnell）→ `Hunyuan3D-2.1-mlx`（去背 + Stage 1 形状 + Stage 2 PBR 贴图）→ Blender 5.3 减面、接地、平滑法线与四视图渲染。 | P0 |
| `FR-05` | `smitharness-media motion-search` / `motion-retarget` 从 `~/.smitharness/motion_library/` 检索真实 CMU 光学动捕或生物力学 BVH，自动完成 T-pose/A-pose Rest 向量对齐、顶向下世界旋转传递、120fps→30fps 重采样与 6 帧无缝循环混合，并输出 8 帧动作表。 | P0 |
| `FR-06` | `smitharness-tool blender-verify` 与 `audio-verify` 校验双格式（`.ogg`/`.wav`）、双目录 SHA-256 字节同步，并自动上传四视图、8 帧动作表与频谱图至控制面。 | P0 |

### 5. 非功能性需求
- `NFR-01`：所有重型推理经 `~/.smitharness/media.lock`（`fcntl.flock`）互斥串行；子进程退出即释放全部统一内存。
- `NFR-02`：子进程通过 `sanitized_env({"HF_HUB_DISABLE_XET": "1", ...})` 继承系统代理并规避 Xet 代理流解码异常。
- `NFR-03`：对 `codex`、`qoder-cn`、`antigravity`、`claude-code` 四款一级子 Agent 完全透明、平等可用。

---

## Part B · 技术设计（Technical Design）

### 6. 本地隔离多模态生产流水线

```mermaid
flowchart LR
    CLI["任意一级子 Agent CLI (codex / qoder-cn / agy / claude)"] --> SM["smitharness-media CLI"]
    SM --> LOCK["media.lock (flock 串行互斥)"]

    LOCK --> A1["venv: audio-music · ACE-Step 1.5 MLX"]
    LOCK --> A2["venv: audio-sfx · TangoFlux 515M (MPS fp32)"]
    LOCK --> G3["venv: gen-3d · mflux + Hunyuan3D-2.1-mlx"]
    SM --> BL["Headless Blender 5.3 · mesh-optimize / motion-retarget"]

    A1 --> DSP["确定性音频母带 (中段裁切 + 等功率循环 + 频谱图)"]
    A2 --> DSP
    G3 --> BL
    BL --> VER["确定性资产门禁 (四视图 Albedo + 8帧动作表 + SHA256同步)"]
```

### 7. 核心 CLI 契约

| 命令 | 关键参数 | 产出与校验 |
| :--- | :--- | :--- |
| `smitharness-media status` | 无 | 输出 6 项引擎布尔就绪 JSON |
| `smitharness-media audio-music` | `--prompt --bpm --duration --seed --out [--mirror] [--preview]` | `.ogg`/`.wav` + 640×240 频谱图 + `AudioCheckResult` JSON |
| `smitharness-media audio-sfx` | `--prompt --duration --seed --steps --out [--mirror] [--preview]` | `.wav`/`.ogg` + 640×240 频谱图 + `AudioCheckResult` JSON |
| `smitharness-media concept-image` | `--prompt --width --height --steps --seed --out` | 768×768 白底标准概念参考图 PNG |
| `smitharness-media mesh-gen` | `--image --steps --seed --out [--no-texture]` | Stage 1+2 原始带 PBR 贴图 GLB |
| `smitharness-media mesh-optimize` | `--in --out --target-tris --height-m [--mirror] [--preview]` | 减面落地 GLB + 带贴图 2×2 四视图 + `GlbCheckResult` JSON |
| `smitharness-media motion-search` | `[--query]` | 匹配 `index.json` 中的 BVH 片段列表 |
| `smitharness-media motion-retarget` | `--rig --bvh --action --out [--mirror] [--previews-dir]` | 保留既有 NLA 轨道的更新 GLB + 4×2 8 帧动作表 PNG |

### 8. 失败模式与缓解策略

| 故障场景 | 现象 | 固化兜底措施 |
| :--- | :--- | :--- |
| HuggingFace Xet 代理流解码失败 | `CAS Client Error: error decoding response body` | 全局注入 `HF_HUB_DISABLE_XET=1` 走标准 HTTPS 续传 |
| TangoFlux 在 MPS fp16 出现 NaN/爆音 | 频谱高频白噪或静音 | Worker 启动即强制 `model.to(torch.float32)` 与 `vae.to(torch.float32)` |
| ACE-Step 生成曲目末尾自然渐弱 | 循环衔接出现 1.5s 空白 | 生成时自动加长 5s，确定性裁切中段满能量主体并做 1.0s 等功率交叉淡化 |
| CMU T-pose 动捕重定向到 A-pose 骨架畸变 | 手臂倒立或 120fps 慢放 | 计算源/目标骨骼向量差 `rotation_difference` + 顶向下世界传递 + 按 `Frame Time` 重采样至 30fps |
| Workbench 四视图不显示 PBR 贴图 | 预览呈白模 | 渲染脚本强制 `color_type='TEXTURE'` 并激活 `Base Color` 链接的 `TEX_IMAGE` 节点 |

---

## Part C · 验收规范（Acceptance Matrix）

| 验收项 | 对应需求 | 验证方式 | 实测验收结果 | 状态 |
| :--- | :--- | :--- | :--- | :--- |
| `AC-01` | `FR-01` | `GET /api/v1/nodes` + `smitharness-media status` | 6/6 本地引擎均上报 `true`，控制台节点页显示完整徽章 | [x] |
| `AC-02` | `FR-02`, `FR-03` | 实机冒烟 + 铁人海岸 M5 Task 1 | 3 首 `.ogg` BGM（热启动 42s，合计 802 KB，频谱零尾部静音）+ 12 项 TangoFlux SFX 全部 15/15 PASS | [x] |
| `AC-03` | `FR-04` | 实机冒烟 + 铁人海岸 M5 Task 3 | `mflux`（17s）+ `Hunyuan3D-2.1-mlx`（203s）+ `mesh-optimize`（2s）产出灯塔/椰棕/别墅 3 座贴图 PBR 地标（合计 1.41 MB） | [x] |
| `AC-04` | `FR-05` | 实机冒烟 + 铁人海岸 M5 Task 2 | 5 套 NLA 动画（含 CMU 真实疾跑与高肘自由泳）重定向 18–19 根骨骼匹配，8 帧动作表肉眼复核自然流畅 | [x] |
| `AC-05` | `FR-06`, `NFR-01..03` | `pytest -v agent/tests` | 10/10 单元测试全过；全程 24 GB 节点零 OOM、同机服务零受影响 | [x] |
