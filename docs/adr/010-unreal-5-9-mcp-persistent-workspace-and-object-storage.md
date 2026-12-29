# ADR-010: Unreal Engine 5.9 多平台原生打包、官方 MCP 混合管线与 S3/R2 外置对象存储

- **状态**：`Accepted`
- **日期**：2026-12-29 *(2026-12-30 落地实施)*
- **决策者**：Smitharness 核心研发
- **关联模块**：`server/internal/storage/`、`server/internal/httpapi/`、`server/internal/store/`、`agent/smitharness/engines/unreal.py`、`agent/smitharness/gitops/merge_queue.py`、`templates/unreal-5-starter/`、`skills/unreal-*`、`console/src/`

---

## 1. 背景与问题（Context）

在 `ADR-008` 与 `SPEC-004` 中，Smitharness 已完成多引擎抽象层与 `unreal` 一级插槽预留。但要真正将 **Unreal Engine 5.9+** 投入高品质多平台原生游戏（Win64 / macOS / Linux / Android / iOS）的自动化生产，必须解决四项与 Godot / Smitharness Engine 截然不同的工程边界问题：

1. **二进制资产与编辑器操作鸿沟**：在 UE6 纯文本 Verse + Scene Graph 成熟前，UE 5.x 的关卡（`.umap`）、蓝图与材质（`.uasset`）底层仍是二进制文件，纯靠文本编辑无法直接操控关卡/蓝图/材质图。
2. **重型工作区与编译缓存开销**：单个 UE 5.9 工程的 `Intermediate/`、`Binaries/` 与 `DerivedDataCache/` 动辄 20–80 GB；若沿用轻量引擎“每任务新建干净 `git worktree`”策略，会导致每次任务重编 C++ 与着色器并迅速耗尽磁盘。
3. **GB 级原生安装包与 1.6 GiB VPS 约束冲突**：UE 多平台打包产物（Win64 `.zip`/安装器、macOS `.dmg`、Android `.apk`、Linux `.tar.gz`）体积通常在 `300 MB ~ 8 GB`，绝不能通过当前 1.6 GiB 共享控制面 VPS 中转或落盘（现有限制 `128 MiB`）。
4. **跨操作系统编译约束**：Win64/Android/Linux 打包需在 Windows/Linux GPU 算力节点执行，macOS/iOS 打包必须在 macOS（含 Xcode）节点执行，需要 `engine + platform` 联合调度。

## 2. 决策驱动因素（Decision Drivers）

- **1.6 GiB 控制面 VPS 绝对红线**：控制面 Go 单二进制不能引入重型云 SDK 或中转大文件流；常驻内存增量须 `< 2 MiB`。
- **四大一级子 Agent 平等性**：UE 5.9 官方 MCP 与无头校验 CLI 必须对 `codex`、`qoder-cn`、`antigravity`、`claude-code` 同等可用。
- **确定性门禁与可回滚**：创作阶段可借助实时 Editor + MCP，但合入 `main` 与发布构建必须 100% 经由无头编译、自动化测试、离线实机录屏/截图校验与 Git 分支原子回滚。
- **零固定席位许可费与低存储成本**：优先支持零出口流量的 Cloudflare R2（及任意 S3 兼容存储如 MinIO / AWS S3）。

## 3. 备选方案（Considered Options）

1. **方案 A：仅使用无头命令行 + 纯 C++（不接 UE 5.9 MCP）**：避免拉起 Editor 进程，但 AI 难以精准调试材质、PCG、Sequencer、蓝图装配与实时 Viewport 构图。
2. **方案 B：扩大控制面 VPS 磁盘与内存直接中转 GB 级安装包**：违背低成本 1.6 GiB VPS 架构原则，且带宽与并发下载极易拖垮控制面。
3. **方案 C：官方 UE 5.9 MCP 混合管线 + 持久化热缓存工作区 + 纯 Go SigV4 预签名外置对象存储（选定）**：创作侧复用 UE 5.9 内置 MCP，验收侧坚守无头 UBT/UnrealEditor-Cmd/RunUAT，大产物全走 S3/R2 客户端直传直下。

## 4. 最终决策（Decision）

1. **混合「UE 5.9 官方 MCP + 无头硬门禁」管线（同构于 ADR-002 Blender 5.3 范式）**：
   - **创作侧**：节点按需启动目标项目的 Unreal Editor，启用官方 `Unreal MCP`（`http://127.0.0.1:8000/mcp`）与 `PythonScriptingTools`（`execute_python`、`search_symbols`、`get_symbol`、`grep_stubs`），并预置项目级 `Content/Python/init_unreal.py`（继承 `unreal.ToolsetDefinition` 暴露资产校验、批量导入、OFPA 检查与 Viewport 截图工具）；通过 `sanitized_env()` 放行回环地址，自动向四大一级子 Agent 注入 MCP 配置。
   - **验收侧**：强制执行无头 `UnrealBuildTool` 编译、`UnrealEditor-Cmd -run=pythonscript` 资产完整性/断引用检查、`-ExecCmds="Automation RunTests ..."` 输出标准 `SMITHARNESS_TESTS_JSON`，以及 `RunUAT BuildCookRun` 打包与脚本化实机漫游采集关键帧截图 + MP4 录屏（送交 Multimodal Aesthetic Critic）。
2. **持久化工作区 + 共享 DDC + Git LFS（`workspace_mode = "persistent"`）**：
   - `MergeQueue` 新增持久化分支工作区模式：UE 项目复用持久化目录 `~/.smitharness/projects/<slug>` 与独立 `UE-LocalDataCachePath` 共享缓存；
   - 每次任务在项目级互斥锁保护下切出 `smitharness/<run_id>` 分支，门禁通过后 Rebase/FF-Merge 回 `main`；失败时保存 `wip/<task_id>` 并执行 `git reset --hard && git clean -fd -e Intermediate/ -e Binaries/ -e DerivedDataCache/ -e Saved/`，彻底回滚源码/资产同时保留热编译缓存。
   - 项目模板强制启用 **OFPA（One File Per Actor）+ World Partition**、**C++ 优先 + 蓝图薄壳**规则与 `.gitattributes` Git LFS 规则。
3. **纯 Go AWS SigV4 预签名 S3/R2 直传直下（零 VPS 流量中转）**：
   - 新增轻量无重型依赖包 `server/internal/storage/s3presign.go`（纯标准库实现 AWS Signature V4 单次 PUT / Multipart 分片上传与 GET 下载预签名，支持 Cloudflare R2 / MinIO / AWS S3）。
   - 控制面不接触安装包二进制流：算力节点申请预签名 URL 直传对象存储，完成后回传 SHA-256 与分片 ETag 落库登记至 `artifacts` 与 `builds.deliverables`；制作人点击下载时由控制面签发 15 分钟限时预签名 GET URL。
4. **`engine + platform` 联合能力调度**：
   - `ClaimNextTask` 对声明了 `payload.target_platform` 的 UE 打包任务，进一步校验 `node.capabilities.engines["unreal"].platforms` 是否包含目标平台，实现 Win64/Android/Linux（Windows/Linux GPU 节点）与 macOS/iOS（Mac 节点）精准分流。

## 5. 影响与权衡（Consequences）

### 正面收益
- 算力节点可稳定生产商业级高品质多端原生游戏，且控制面 VPS 内存与磁盘占用保持极低水平。
- 保留 `Intermediate/` 与 `DDC` 热缓存使增量编译和二次 Cook 耗时从数十分钟降至分钟级。

### 负面成本与缓解措施
- 单节点上同一 UE 项目无法多任务同时改同一个持久化目录 → 通过项目级互斥锁 + Planner DAG 按模块/关卡目录串行化写操作，无引擎依赖的 `blender_3d`/`audio` 任务仍可在普通工作树或其他节点并行执行。
- 实时 Editor 进程可能崩溃或卡死 → 节点侧通过 `UnrealMCPSupervisor` 监控端口健康与看门狗超时，失败自动重启并释放锁；打包与最终验证前自动关闭交互 Editor 防止 `.uasset` 文件句柄冲突。

## 6. 落地验证与关联代码（Verification & Links）

- 关联规格：[SPEC-005](../specs/005-unreal-5-9-native-mcp-and-object-storage.md)
- 既有插槽：`agent/smitharness/engines/unreal.py`、`server/internal/store/migrations/0003_project_engine.sql`
