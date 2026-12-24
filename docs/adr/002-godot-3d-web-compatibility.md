# ADR-002: 专注 Godot 4 3D 与 WebGL 2.0 在线试玩优先

## 决策
1. 专注 **Godot 4 3D** 引擎，搭配无头 **Blender 4.5 LTS**（`bpy` 脚本生成 3D PBR 模型与动画）与 **Python DSP**（代码生成 44.1 kHz WAV 音效）。
2. 新游戏默认采用 `gl_compatibility`（WebGL 2.0 兼容渲染器）+ 单线程 WebAssembly 导出预设，确保制作人在控制台点击「浏览器试玩 3D」即可在任意现代浏览器中直接运行 3D 游戏，不受 COOP/COEP 限制。
3. 废弃旧版常驻 GUI Blender MCP 守护进程，改为每次通过无头 `Blender --background --factory-startup --python <script.py>` 执行，100% 可复现、受 Git 管控、无端口冲突与崩溃僵尸进程。
