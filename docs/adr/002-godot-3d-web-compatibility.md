# ADR-002: Godot 4 3D + 单线程 WebGL 2.0 在线试玩优先与混合 Blender 管线

- **状态**：`Accepted`（2026-12-25 修订：纳入可选实时 Blender 5.3 MCP + 强制无头校验门禁）
- **日期**：2026-12-24（修订：2026-12-25）
- **关联模块**：`agent/smitharness/harness/godot_3d.py`、`agent/smitharness/harness/blender_pbr.py`、`agent/smitharness/harness/web_qa.py`、`server/internal/play/zipfs.go`

---

## 1. 背景与问题

游戏开发 Agent 产出的构建如果只能导出原生二进制包，制作人每次验收都需要手工下载、解压、跨平台排障，无法形成高频「试玩 → 打分 → 反思迭代」闭环；同时 3D 模型生成若缺乏确定性几何与渲染校验，极易出现缺 UV、无蒙皮权重、动画穿帮或包体膨胀导致浏览器黑屏。

## 2. 决策驱动因素

- 制作人在控制台点击「在线试玩」须在普通现代浏览器中零插件秒开，不依赖特殊 COOP/COEP 响应头或 SharedArrayBuffer 隔离限制。
- 3D 资产必须兼具创作灵活性（交互式建模与 AI 生 3D）与 100% 确定性的自动化验收。
- 引擎无头测试必须杜绝内存与资源退出泄漏，避免 WebGL 长时运行崩溃。

## 3. 备选方案

1. **多线程 SharedArrayBuffer WebAssembly + Forward+**：需要跨站 COOP/COEP 严格隔离头，且 WebGL 2.0 兼容性差、部分浏览器无法运行。
2. **仅原生桌面构建**：制作人远程验收链路过长，无法统一在控制台嵌入试玩与 Chrome 自动化回归。
3. **Godot 4 `gl_compatibility` + 单线程 WebGL 2.0 + 混合 Blender 5.3 管线（选定）**。

## 4. 最终决策

1. **WebGL 2.0 在线试玩优先**：默认起步模板（`templates/godot-3d-starter/`）锁定 `gl_compatibility` 渲染器与**单线程 WebAssembly** 导出预设，单包体积硬门禁 `≤ 35 MB`，服务端通过 `play/zipfs.go` 直接从磁盘 ZIP 零解压流式托管至 `/play/{ticket}/`。
2. **沙箱安全无头验证**：`godot_3d.py` 在受限子 Agent 沙箱中自动隔离临时可写 `HOME` 并只读软链宿主 `export_templates`，强制校验 `Godot --headless --import`、`res://tests/test_runner.tscn` 全量通过与零退出资源泄漏（无 `resources still in use at exit` / `ObjectDB leaked`）。
3. **混合 Blender 5.3 资产管线**：
   - **创作侧**：同时支持无头 `bpy` 脚本、本地 AI-to-3D（`smitharness-media`）及算力节点按需启停的实时 **Blender 5.3 MCP**（`BlenderMCPManager` 仅在 `blender_3d` 任务期间自动拉起监听 `localhost:9876` + `blender-skills`，任务结束后立即优雅退出，不常驻桌面）。
   - **验收侧（绝对无头确定性）**：无论采用何种创作路径，所有进入 `art/exports/*.glb` 的资产必须通过无头 `Blender --background --factory-startup` 完成面数、UV、PBR 材质、骨骼蒙皮（`JOINTS_0`/`WEIGHTS_0`）、`art/exports ↔ game/assets/models` SHA-256 字节同步校验，并自动渲染 2×2 四视图与 4×2 8 帧动作联系表。

## 5. 影响与权衡

### 正面收益
- 任何现代浏览器可直接打开 `/play/{ticket}/` 体验完整 3D 游戏与音效；Chrome 无头实机 QA（`.smitharness/qa_script.json`）可自动完成 19+ 阶段交互与帧间像素差值断言。
- 实测在《铁人海岸》M5 11 件 PBR GLB + 15 段 AI 音频规模下，WebGL 导出包仅 `12.63 MB`。

### 负面成本与缓解措施
- `gl_compatibility` 不支持部分重型桌面级全局光照特性 → 在技能库 `godot-3d-architecture` 中明确 ACES Filmic 色调映射、程序化天空与低开销海面/环境 Shader 最佳实践。

## 6. 落地验证与关联代码

- Godot & WebGL Harness：[godot_3d.py](../../agent/smitharness/harness/godot_3d.py)、[web_qa.py](../../agent/smitharness/harness/web_qa.py)
- Blender PBR & 8 帧表门禁：[blender_pbr.py](../../agent/smitharness/harness/blender_pbr.py)
- 安全 ZIP 试玩服务：[zipfs.go](../../server/internal/play/zipfs.go)
