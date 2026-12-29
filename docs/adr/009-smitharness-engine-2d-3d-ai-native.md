# ADR-009: Smitharness Engine — 2D + 3D + 2.5D 统一 AI 原生游戏引擎架构

- **状态**：`Accepted`
- **日期**：2026-12-29
- **决策者**：Smitharness 核心研发
- **关联模块**：`engine/`、`templates/smitharness-engine-starter/`、`skills/smitharness-engine-*`、`agent/smitharness/engines/smitharness_engine.py`

---

## 1. 背景与问题（Context）

传统游戏引擎（Godot / UE）本质上是面向“人类在桌面 GUI 编辑器点击鼠标”设计的，在 AI 全自动研发闭环中存在 5 类结构性摩擦：
1. 隐藏元数据与二进制黑盒（`.import` / `.uasset`）；
2. 单场景大文件导致多 Worktree 并行合并冲突；
3. 庞大且易漂移的 API 表面积诱发大模型幻觉；
4. 运行态黑盒化导致浏览器 QA 只能盲点相对坐标并靠像素方差猜测游戏状态；
5. C++ 编译成重型 WebAssembly 导致 2D/轻量 3D Web 包体膨胀、加载慢，且 GDScript 的 LLM 一次通过率弱于 TypeScript。

## 2. 决策驱动因素（Decision Drivers）

- **AI 一次通过率最大化**：纯文本、OFPA 细粒度拆分、严格 TypeScript + Zod Schema、窄表面 API 与引擎自描述清单（`introspect`）。
- **2D + 3D + 2.5D 统一而不割裂**：AI 只需掌握一套 ECS/物理/UI/音频/QA 概念，同时不同空间模式拥有一等原生体验。
- **确定性无头仿真 + 白盒语义 QA**：Node.js 下 1000x 速无头跑完真实物理断言，浏览器里同时具备语义快照与碰撞体调试叠加图。
- **Web-First 极致轻量与零许可费用**：全开源免费栈（MIT / Apache-2.0），产物无缝兼容现有 `/play/{ticket}/` 零解压 ZipFS。

## 3. 备选方案（Considered Options）

1. **直接让 AI 写裸 Three.js + 散装 JS/HTML**：缺少统一 ECS、确定性物理、资产链接校验与标准 QA 观测口，每次项目都会长出无法复用的意大利面代码。
2. **Rust (`wgpu` + `rapier3d`) 自研原生内核**：底层图形渲染研发周期长（3–6 个月起），且 AI 编写 Rust 玩法代码的编译耗时与借用检查摩擦高。
3. **协议优先的 TypeScript 统一内核 + 封装 Three.js WebGPU/WebGL2 + Rapier2D/3D WASM（选定 · 路线 A）**：3–6 周即可形成完整生产力，直接吃满大模型 TypeScript 编码红利；同时把底层渲染封装在 `SceneRenderer` 接口后，未来可按需无缝替换底层后端。

## 4. 最终决策（Decision）

1. **仓库内协同演进**：引擎作为 `engine/` 子目录（npm 包名 `@smitharness/engine`，单包多子路径导出 `.` / `./core` / `./runtime` / `./test` / `./cli`）与平台同步迭代。
2. **2D + 3D + 2.5D 统一架构**：
   - 内部统一右手 Y-up 规范变换 `Transform3D`，Schema 支持 `transform2d` 简写自动归一化到 XY 平面并附带 `(layer, zOrder)` 确定性排序。
   - 显式 `space: "2d" | "3d" | "2.5d"` 决定默认相机、物理引擎（`2d` → `@dimforge/rapier2d-compat`；`3d`/`2.5d` → `@dimforge/rapier3d-compat`）与光照管线。
   - 底层封装 `three`，严禁游戏业务代码直接操作 Three.js 对象；引擎全权管理 GPU 资源释放与 Debug 碰撞体叠加通道。
3. **声明式引擎托管 DOM UI 层**：
   - `ui/*.ui.json` 由引擎渲染为 Canvas 上层沙箱 Flex DOM，天然具备清晰中日英字体、自适应排版、自动 `data-ui-id` 绑定与无障碍/焦点导航，与游戏逻辑通过只读 ViewModel 与 `EventBus` 单向解耦。
4. **AI 语义观测协议（`window.__SMITHARNESS_ENGINE__`）**：
   - 统一提供 `snapshot()`（tick、fps、drawCalls、可见实体坐标/屏幕投影框/状态、UI 控件精确矩形坐标、活跃音频）、`setDebugMode('colliders' | 'bounds' | 'wireframe' | 'none')`、`stepFrames()`、`injectState()`、`clickUi()`。
5. **四条标准 CLI 契约（`smitharness-engine`）**：
   - `check`（Zod Schema + `tsc --noEmit` + 跨文件资产/GLB 动画名/碰撞体尺度/镜像同步静态链接器）
   - `test`（Node.js 确定性无头仿真测试，输出 `SMITHARNESS_TESTS_JSON`）
   - `build`（Vite 静态构建 + `web-build.zip` + 包体预算门禁）
   - `introspect`（输出机器可读组件 Schema 与 API 清单供 Agent Prompt 动态注入）
6. **反内卷边界**：不做重型可视化桌面编辑器，不追赶 UE 的影视级全局光照；聚焦 AI 生成成功率、白盒自动化验收与轻量 Web 即点即玩。

## 5. 影响与权衡（Consequences）

### 正面收益
- 独立游戏仓库可做到 2D 1–5 MB / 3D 轻量化秒开，彻底摆脱 Godot `.import` 与 WASM 体积负担。
- Chrome QA 升级为“结构化语义断言 + 碰撞体叠加视觉审计”双保险。

### 负面成本与缓解措施
- 独立游戏仓库需锁定 `@smitharness/engine` 依赖 → 支持本地构建包路径与发布版本锁定，确保游戏仓库可脱离主仓库独立构建。
- WebGL2/WebGPU 在不同浏览器存在细微差异 → 渲染器默认以稳定的 WebGL2（ACES Filmic + 标准 PBR）运行，并在接口层预留 WebGPU 后端切换。

## 6. 落地验证与关联代码（Verification & Links）

- 引擎源码：`engine/src/`
- 自动化测试：`cd engine && pnpm typecheck && pnpm test && pnpm build`
- 模板与技能：`templates/smitharness-engine-starter/`、`skills/smitharness-engine-*`
- 关联 Spec：[SPEC-004](../specs/004-multi-engine-and-smitharness-engine.md)
