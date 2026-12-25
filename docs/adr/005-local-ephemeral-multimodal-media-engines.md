# ADR-005: Apple Silicon 隔离临时子进程本地 AI 多模态生产引擎架构

- **状态**：`Accepted`
- **日期**：2026-12-25
- **关联模块**：`agent/smitharness/harness/media_*.py`、`agent/smitharness/harness/motion_retarget.py`、`agent/smitharness/harness/cli_media.py`、`deploy/install-media-engines.sh`、`deploy/setup-motion-library.py`

---

## 1. 背景与问题

实战验证表明，纯代码合成（正弦波/白噪声波形拼接）生成的音乐与拟音质感粗糙，纯代码硬写关键帧的游泳与跑步骨骼动画极易僵硬穿帮，纯几何拼装的场景模型难以呈现丰富的有机轮廓与 PBR 贴图细节。但若引入商业云端音画/3D API，会带来持续按量计费和密钥管理负担；若在 24 GB 统一内存的 Apple Silicon 算力节点（且同机运行 Godot、Blender、Chrome 与其他常驻服务）上同时常驻多个 AI 模型服务，又会瞬间 OOM。

## 2. 决策驱动因素

- **零额外云端推理成本**：优先采用可在 Apple Silicon（MLX / MPS）本地运行的开源权重模型。
- **24 GB 统一内存硬安全线**：同一时刻绝不允许超过 1 个重型生成模型常驻显存/内存，且不能污染主 Agent 虚拟环境或同机其他应用。
- **跨 Agent 平等可调用**：无论由 `codex`、`qoder-cn`、`antigravity` 还是 `claude-code` 执行任务，均可一条命令完成「AI 生成 → 确定性后处理 → 硬门禁验收」。

## 3. 备选方案

1. **云端商业 API（Suno / ElevenLabs / Meshy / Tripo）**：持续付费、受网络与外部配额限制、资产复现依赖外部服务。
2. **本地常驻多个 FastAPI 模型服务**：在 24 GB Apple Silicon 上极易与 Blender/Godot/Chrome 争抢内存导致 Swap 抖动或崩溃。
3. **隔离 `uv` 虚拟环境 + 文件锁串行临时子进程 + 统一 `smitharness-media` CLI（选定）**。

## 4. 最终决策

1. **三套完全隔离的本地引擎虚拟环境（`~/.smitharness/media_envs/`）**：
   - `audio-music`：**ACE-Step 1.5（MLX 加速）** — 生成 48 kHz 立体声管弦/流行配乐，由确定性母带管线自动加长生成、裁切中段满能量主体、做 1.0 秒等功率交叉淡化并编码为无缝循环 `.ogg`（Vorbis，经 `soundfile/libsndfile` 原生输出，零 `ffmpeg` 依赖）。
   - `audio-sfx`：**TangoFlux 515M（MPS 强制 `float32` 防 NaN/高频杂音）** — 生成 44.1 kHz 真实拟音 Foley `.wav` 并完成去直流、静音裁剪、响度归一化与 `-1.0 dBFS` 峰值限幅。
   - `gen-3d`：**mflux（FLUX.1-schnell 4-bit MLX）+ Hunyuan3D-2.1-mlx（Stage 1 形状 + Stage 2 PBR 贴图）** — 先产出纯白底标准概念参考图，再图生双阶段 PBR 3D 网格，随后交由无头 **Blender 5.3 `mesh-optimize`** 确定性减面至 WebGL 预算、中心落地 `Z=0`、补齐 UV/AO 并以紧凑 JPEG 打包贴图导出 `.glb`。
2. **本地人形动捕 BVH 库与自动重定向（`~/.smitharness/motion_library/`）**：
   - 内置真实 CMU 光学动捕 BVH（如疾跑 `09_01.bvh`、慢跑、自然步行）与铁人三项等专项生物力学 BVH；
   - `motion-retarget` 通过 Blender 5.3 自动计算源/目标骨骼 Rest Pose 向量差（`t_dir.rotation_difference(s_dir)`）兼容 T-pose 与 A-pose，顶向下传递世界四元数旋转、将 120fps 光学动捕精准重采样为 30fps，并在末尾 6 帧做无缝循环 Slerp。
3. **文件锁串行与代理容错**：
   - 所有重型模型调用均经 `acquire_media_lock(~/.smitharness/media.lock)`（`fcntl.flock`）互斥串行，在独立子进程退出后立即归还 100% 统一内存。
   - 子进程统一注入 `HF_HUB_DISABLE_XET=1` 与系统代理环境变量，规避代理环境下 Xet 流解码异常。
4. **节点能力自动探测上报**：`probe_media_engines()` 实时上报 `ace_step` / `tangoflux` / `mflux` / `hunyuan3d_mlx` / `motion_library` / `ogg_audio` 就绪状态至控制面与控制台节点页。

## 5. 影响与权衡

### 正面收益
- 零额外 API 费用；热启动速度可控（实测 M5 Pro：`mflux` ~17s、`ACE-Step 1.5` ~42s、`Hunyuan3D-2.1-mlx` 双阶段 ~3.4min、`Blender mesh-optimize` ~2s、`BVH retarget` ~4s）。
- 实测《铁人海岸》M5 全套 3 首 AI `.ogg` BGM 仅 `802 KB`，3 座 AI-3D 地标 PBR 模型合计 `1.41 MB`，整体 WebGL 包体反而较纯 WAV 时代缩小至 `12.63 MB`。

### 负面成本与缓解措施
- 首次冷启动需从 HuggingFace 缓存模型权重（总计约 25 GB 磁盘） → 由 `deploy/install-media-engines.sh` 与预缓存脚本一次性完成，冷下载超时配置至 `900s–1800s`，后续均为秒/分钟级离线本地推理。

## 6. 落地验证与关联代码

- 多模态 CLI 与锁：[cli_media.py](../../agent/smitharness/harness/cli_media.py)、[media_lock.py](../../agent/smitharness/harness/media_lock.py)
- 音画与动作引擎：[media_audio.py](../../agent/smitharness/harness/media_audio.py)、[media_3d.py](../../agent/smitharness/harness/media_3d.py)、[motion_retarget.py](../../agent/smitharness/harness/motion_retarget.py)
- 安装与动捕脚本：[install-media-engines.sh](../../deploy/install-media-engines.sh)、[setup-motion-library.py](../../deploy/setup-motion-library.py)
