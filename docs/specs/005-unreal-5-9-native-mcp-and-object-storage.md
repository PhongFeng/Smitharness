# SPEC-005: Unreal Engine 5.9 多平台原生打包、官方 MCP 混合管线与外置对象存储

- **状态**：`Verified`
- **负责人**：Smitharness 核心研发
- **创建 / 更新日期**：2026-12-29 / 2026-12-30
- **关联 ADR**：[ADR-008](../adr/008-multi-engine-adapter-architecture.md), [ADR-010](../adr/010-unreal-5-9-mcp-persistent-workspace-and-object-storage.md)
- **影响范围**：`server/` | `agent/` | `console/` | `templates/unreal-5-starter/` | `skills/unreal-*` | `deploy/`

---

## Part A · 需求规格（Requirements）

### 1. 背景与问题陈述
`SPEC-004` 已完成多引擎插件架构、Godot 4 回归与自研 Smitharness Engine（2D/3D/2.5D Web-first），并在数据库、控制面与 `agent/smitharness/engines/unreal.py` 中预留了 `unreal` 一级插槽。

为支持制作人使用 **Unreal Engine 5.9+** 生产高品质 3A/AA 多平台可安装原生游戏（Win64 / macOS / Linux / Android / iOS，不做 Web），需要补齐四条核心链路：
1. **官方 Unreal MCP 混合研发管线**（创作期实时 Editor + `PythonScriptingTools`，验收期无头编译与 Automation 测试）；
2. **UE 持久化热缓存工作区与 Git LFS 合并队列**（避免重复编译几十 GB 缓存与二进制 `.uasset` 冲突）；
3. **多平台 `RunUAT BuildCookRun` 打包 + 离屏实机漫游录屏/截图 QA**；
4. **S3/R2 预签名外置对象存储直传与多平台安装包下载分发**（严守控制面 1.6 GiB VPS 约束）。

### 2. 目标与量化成功指标（Goals & Metrics）
- **多平台打包端到端跑通**：至少跑通 `Win64`（Windows GPU 节点）与 `macOS`（Apple Silicon 节点）两个原生目标平台的自动化 Cook & Package，并预留 `Linux` / `Android` / `iOS` 打包参数与平台能力校验。
- **增量编译与门禁效率**：借助持久化热缓存工作区与共享 DDC，单次 C++ 小改动增量编译 + 无头资产/Automation 门禁耗时 `< 3 min`；失败回滚耗时 `< 10s` 且不损坏热缓存。
- **大产物零中转存储**：支持最大 `10 GiB` 原生安装包通过 S3/R2 Multipart 预签名直传；控制面 Go 进程上传/下载期间常驻内存增量 `< 2 MiB`、VPS 本地磁盘增量 `= 0 B`。
- **可视化实机验收闭环**：每次 `verify` 构建自动产出 ≥ 4 张关键帧实机截图 + 1 段 15–45 秒 H.264 MP4 实机漫游录屏，完整接入现有 `Scorecard v2` 与 `Multimodal Aesthetic Critic`。
- **四大一级子 Agent 平等支持**：`codex`、`qoder-cn`、`antigravity`、`claude-code` 均可无差别调用本地 UE 5.9 官方 MCP 与 `smitharness-tool engine-verify`。

### 3. 明确非目标（Non-Goals / Out of Scope）
- **不支持 UE Web/HTML5 导出**（Epic 官方早已移除，Web 游戏由 Smitharness Engine / Godot 承担）。
- **本期不接入实时 Pixel Streaming（WebRTC 远程推流）**：本期采用“多平台原生安装包下载 + 自动实机 QA 录屏/截图回放”闭环；Pixel Streaming 作为后续独立增强项评估。
- **本期不涵盖主机平台（PS5 / Xbox / Switch）NDA SDK 打包**（仅保留平台标识扩展位）。

### 4. 功能性需求（Functional Requirements）

| 编号 | 需求描述 | 优先级 | 触发方 |
| :--- | :--- | :--- | :--- |
| `FR-01` | 控制面新增纯 Go S3/R2 SigV4 预签名存储适配层（单次 PUT + 分片 Multipart Upload + 限时 GET 下载），支持 `storage_backend = local \| s3` 配置 | P0 | 控制面 / 算力节点 |
| `FR-02` | 新增 Node 大产物直传协议：`POST /api/v1/node/runs/{id}/artifacts/presign` 与 `POST /api/v1/node/runs/{id}/artifacts/commit`（含 SHA-256 校验与 `deliverables` 绑定） | P0 | 算力节点 Agent |
| `FR-03` | 新增 Operator 安装包下载票据接口：`POST /api/v1/builds/{id}/deliverables/{idx}/download-url`，返回限时 15 分钟预签名下载链接并记审计日志 | P0 | 制作人 / 控制台 |
| `FR-04` | 控制面 `ClaimNextTask` 支持 `engine + target_platform` 联合匹配调度，将不同目标平台打包任务精准路由至具备对应 OS/SDK 的算力节点 | P0 | 控制面调度器 |
| `FR-05` | `MergeQueue` 实现 `workspace_mode = "persistent"`（项目持久化工作区 + 独立分支 + 共享 DDC + 失败 `wip/<task_id>` 保底与保留编译缓存的干净回滚 + Git LFS 支持） | P0 | Agent GitOps |
| `FR-06` | Agent 新增 `UnrealMCPManager`：在 `execute` 阶段按需拉起目标项目 UE 5.9 Editor（启用 `Unreal MCP` + `PythonScriptingTools`），健康探测 `127.0.0.1:8000/mcp`，自动为 4 大子 Agent 注入 MCP 配置；在进入无头门禁/打包前安全关闭 Editor 释放文件锁 | P0 | Agent 内核 / 子 Agent |
| `FR-07` | 实现 `UnrealEngineAdapter.verify_project()`：调用 `UnrealBuildTool` 编译 C++ + `UnrealEditor-Cmd -run=pythonscript` 执行资产健康/断引用/OFPA 校验 + `-ExecCmds="Automation RunTests ..."` 输出标准 `SMITHARNESS_TESTS_JSON` | P0 | Agent Harness |
| `FR-08` | 实现 `UnrealEngineAdapter.export_build()` 与 `run_runtime_qa()`：按 `target_platforms` 调用 `RunUAT BuildCookRun` 打包并归档（Win64 `.zip` / macOS `.dmg` / Linux `.tar.gz` / Android `.apk`），同时运行脚本化实机 QA 采集关键帧截图与 MP4 录屏上传 | P0 | Agent Verify |
| `FR-09` | 提供 `templates/unreal-5-starter/`（预配 OFPA、C++ 模块、启用 `Unreal MCP` & `Python Editor Script`、内置 `Content/Python/init_unreal.py` 工具集、Automation 测试骨架与 `.gitattributes` LFS）及 `skills/unreal-{cpp-architecture,mcp-workflow,qa-packaging}/SKILL.md` | P0 | Bootstrap / 子 Agent |
| `FR-10` | 控制台升级：建项选 Unreal 5.9 时支持多选目标平台（Win64 / macOS / Linux / Android / iOS）；节点页展示 UE 版本、MCP 就绪状态与支持平台列表；构建页支持分平台安装包一键下载 + 内嵌 QA 实机录屏 MP4 播放器 | P1 | 制作人 / 控制台 |

### 5. 非功能性需求（Non-Functional Requirements）

| 编号 | 维度 | 硬性指标 / 约束 |
| :--- | :--- | :--- |
| `NFR-01` | 控制面资源边界 | `server/` 新增纯 Go SigV4 签名器，不引入 AWS SDK v2；单二进制体积增量 `< 1 MiB`，常驻内存增量 `< 2 MiB`，大文件零中转 |
| `NFR-02` | 多 Agent 平等性 | UE 5.9 官方 MCP 与 `smitharness-tool engine-verify` 对 `codex`、`qoder-cn`、`antigravity`、`claude-code` 同等可用 |
| `NFR-03` | 凭据安全与脱敏 | 对象存储 `ACCESS_KEY` / `SECRET_KEY` 仅保存在控制面服务端，绝不下发至算力节点或控制台；算力节点仅获单对象限时预签名 URL；`sanitized_env()` 剥离全部 `SMITHARNESS_*` 密钥并放行 `127.0.0.1:8000` |
| `NFR-04` | 资产同步与大文件治理 | 严格开启 Git LFS；单次安装包上传支持分片重试（每片 64 MiB，最多重试 3 次），过期对象存储产物支持按保留策略（如每项目保留最近 10 个构建）自动生命周期清理 |

---

## Part B · 技术设计（Technical Design）

### 6. 核心流程与交互图（Mermaid）

```mermaid
sequenceDiagram
    autonumber
    actor Producer as 制作人 (Console)
    participant Server as Control Plane (Go + PG + SigV4)
    participant S3 as Object Storage (R2 / S3 / MinIO)
    participant Node as UE Compute Node (Win64 GPU / macOS)
    participant Editor as UE 5.9 Editor (Unreal MCP :8000)
    participant UAT as UBT / UnrealEditor-Cmd / RunUAT

    Producer->>Server: POST /api/v1/projects {engine: "unreal", target_platforms: ["win64", "macos"]}
    Server-->>Node: Claim execute task (匹配 engine=unreal + 持久化工作区锁)

    rect rgb(30, 41, 59)
        Note over Node,Editor: 创作阶段（可选实时 MCP）
        Node->>Node: MergeQueue.checkout_persistent_branch("smitharness/<run_id>")
        Node->>Editor: 启动 UE 5.9 Editor + 探活 http://127.0.0.1:8000/mcp
        Node->>Editor: 子 Agent 通过 MCP 调用 search_symbols / execute_python / viewport_screenshot
        Node->>Editor: 优雅关闭 Editor（释放 .uasset 锁）
    end

    rect rgb(23, 37, 84)
        Note over Node,UAT: 无头门禁 & 多平台打包阶段
        Node->>UAT: UBT 编译 C++ + UnrealEditor-Cmd Python 资产/OFPA 检查 + Automation Tests
        UAT-->>Node: SMITHARNESS_TESTS_JSON (exit 0)
        Node->>Node: MergeQueue FF-Merge -> main + git lfs push
        Node->>UAT: RunUAT BuildCookRun -platform=Win64 + 实机 QA 录屏/截图
    end

    Node->>Server: POST /api/v1/node/runs/{id}/artifacts/presign (申请 Multipart PUT URLs)
    Server-->>Node: 返回限时预签名分片 URLs + upload_id
    Node->>S3: 直传 64 MiB 分片（不经控制面 VPS）
    Node->>Server: POST /api/v1/node/runs/{id}/artifacts/commit (校验 ETag/SHA-256 落库)
    Node->>Server: POST /api/v1/node/runs/{id}/complete (提交 deliverables + previews + Scorecard)

    Producer->>Server: POST /api/v1/builds/{id}/deliverables/0/download-url
    Server-->>Producer: 15 分钟限时预签名 GET URL
    Producer->>S3: 高速下载原生安装包试玩 -> 提交反馈 -> Reflect
```

### 7. 接口、数据库与 CLI 契约

#### 7.1 数据库迁移（`server/internal/store/migrations/0004_external_storage_and_platforms.sql`）
```sql
ALTER TABLE artifacts
    ADD COLUMN IF NOT EXISTS storage_backend TEXT NOT NULL DEFAULT 'local',
    ADD COLUMN IF NOT EXISTS object_key TEXT NOT NULL DEFAULT '';

ALTER TABLE tasks
    ADD COLUMN IF NOT EXISTS required_platform TEXT NOT NULL DEFAULT '';

CREATE INDEX IF NOT EXISTS idx_tasks_platform_status ON tasks(status, required_platform);
```
- 兼容原则：现有 `artifacts` 默认 `storage_backend = 'local'`，零迁移成本；新外置对象写入 `storage_backend = 's3'` 与 `object_key`。

#### 7.2 控制面 HTTP API
1. **`POST /api/v1/node/runs/{id}/artifacts/presign`**（Node Bearer 鉴权）
   - 请求：`{ "project_id": "proj_...", "kind": "native_build|qa_video|screenshot", "filename": "game-win64.zip", "media_type": "application/zip", "size_bytes": 1610612736, "sha256": "...", "part_size_bytes": 67108864 }`
   - 响应：
     - 小于 `64 MiB`：返回 `{ "mode": "single", "artifact_token": "...", "object_key": "...", "put_url": "https://...", "expires_at": "..." }`
     - 大于等于 `64 MiB`：控制面调用 S3 `CreateMultipartUpload` 并返回 `{ "mode": "multipart", "artifact_token": "...", "object_key": "...", "upload_id": "...", "part_urls": [{"part_number": 1, "put_url": "..."}, ...] }`
2. **`POST /api/v1/node/runs/{id}/artifacts/commit`**（Node Bearer 鉴权）
   - 请求：`{ "artifact_token": "...", "upload_id": "...", "parts": [{"part_number": 1, "etag": "..."}], "sha256": "...", "size_bytes": 1610612736 }`
   - 行为：若为 Multipart 则先完成 `CompleteMultipartUpload`，随后写入 `artifacts` 表返回标准 `domain.Artifact` JSON。
3. **`POST /api/v1/builds/{id}/deliverables/{idx}/download-url`**（Operator Bearer 鉴权）
   - 响应：`{ "url": "https://...", "filename": "game-win64.zip", "platform": "win64", "size_bytes": 1610612736, "sha256": "...", "expires_at": "..." }`
   - 当产物为 `storage_backend = 'local'` 时，回退签发现有 `/api/v1/artifacts/{id}/content` 链接。

#### 7.3 服务端环境变量配置（`deploy/smitharness.service`）
- `SMITHARNESS_S3_ENDPOINT`（如 `https://<account>.r2.cloudflarestorage.com` 或 `http://minio:9000`）
- `SMITHARNESS_S3_REGION`（R2 固定 `auto`）
- `SMITHARNESS_S3_BUCKET`（如 `smitharness-builds`）
- `SMITHARNESS_S3_ACCESS_KEY_ID` / `SMITHARNESS_S3_SECRET_ACCESS_KEY`
- `SMITHARNESS_S3_PUBLIC_ENDPOINT`（可选，用于自定义下载域名）
- 未配置 S3 环境变量时自动降级为仅支持 `local`（保持现有 Web 引擎部署零新增依赖）。

#### 7.4 Agent 节点配置扩展（`deploy/agent.example.yaml`）
```yaml
unreal:
  engine_root: "C:/Program Files/Epic Games/UE_5.9"   # 或 /Users/Shared/Epic Games/UE_5.9
  ddc_dir: "~/.smitharness/ue_ddc"                    # 共享 DerivedDataCache 目录
  mcp_port: 8000                                      # 官方 Unreal MCP 本地端口
  enable_live_mcp: true                               # execute 阶段自动启动交互 Editor MCP
  platforms: ["win64", "android"]                     # 本节点可打包平台（由探活自动校验 SDK）
  build_config: "Development"                         # Development | Shipping
  qa_video_sec: 25                                    # 实机漫游录屏时长
```

#### 7.5 UE 5.9 项目模板内置契约（`templates/unreal-5-starter/`）
- `game/Game.uproject`：默认开启 `ModelContextProtocol`、`PythonScriptPlugin`、`GameplayAbilities`、`PCG` 与 `WorldPartition`（OFPA）。
- `game/Source/Game/`：最小可编译 C++ 模块 + `Automation` 单元测试套件（支持输出 `SMITHARNESS_TESTS_JSON`）。
- `game/Content/Python/init_unreal.py`：注册 `SmitharnessToolset(unreal.ToolsetDefinition)`，提供：
  - `validate_project_assets()`：扫描断引用、未保存脏包、非 OFPA 大地图、贴图/面数超预算并输出 JSON；
  - `import_pbr_glb(src_glb, dest_content_path)`：通过 Interchange 框架无头导入 Blender 5.3 `.glb`；
  - `capture_qa_sequence(script_json, out_dir)`：驱动 PIE/Movie Render Queue 录制实机关键帧截图与 MP4。
- `.gitattributes`：自动配置 Git LFS 跟踪 `*.uasset`、`*.umap`、`*.glb`、`*.fbx`、`*.wav`、`*.ogg`、`*.png`、`*.exr`。

#### 7.6 跨平台打包与节点路由规则
- `ClaimNextTask` SQL 过滤条件扩展：
  ```sql
  AND (
    t.required_platform = ''
    OR EXISTS (
      SELECT 1 FROM jsonb_array_elements_text(
        COALESCE(n.capabilities->'engines'->p.engine->'platforms', '[]'::jsonb)
      ) AS plat
      WHERE plat = t.required_platform
    )
  )
  ```
- 若 UE 项目配置多目标平台（如 `["win64", "macos"]`），`ApproveMilestone` 在末尾自动生成按平台拆分的 `verify` 任务（或主 `verify` 跑代码/资产/QA + 各平台独立 `package` 子任务汇总写入同一 Build 的 `deliverables`）。

### 8. 失败模式、降级与恢复策略（Failure Modes）

| 故障场景 | 预期行为 | 恢复路径 |
| :--- | :--- | :--- |
| UE 5.9 Editor MCP 启动超时或崩溃 | `UnrealMCPManager` 强杀残留进程，记录 `mcp_degraded` 事件并降级为纯无头 C++/Python 脚本执行 | 门禁仍强制运行无头 UBT/UnrealEditor-Cmd，质量标准不降级 |
| Editor 未及时释放 `.uasset` 文件锁导致 `RunUAT` 失败 | `UnrealAdapter` 在进入无头门禁前强制发送优雅退出并等待进程退出（超时 15s 后强制终止） | 自动重试门禁命令 |
| 二进制 `.uasset`/`.umap` 合并冲突 | 拒绝强制覆盖 `main`，保存现场到 `wip/<task_id>` 并执行保留 `Intermediate/`/`DDC` 的安全回滚 | 在控制台查看冲突文件，调整 DAG 串行顺序或由子 Agent 重新基于最新 `main` 脚本化生成 |
| 多 GB 分片上传中途断网 | 单片（64 MiB）自动指数退避重试 3 次；全部失败时调用 S3 `AbortMultipartUpload` 避免孤儿分片计费 | 节点标记失败，操作员重跑 `verify` 任务 |
| 控制面未配置 S3 环境变量却触发 UE 打包 | `presign` 返回清晰 `503 object storage not configured for large native builds` 错误 | 配置 R2/S3/MinIO 环境变量后重试 |
| 某目标平台节点离线（如仅有 Win64 节点在线，无 macOS 节点） | `win64` 打包正常完成并产出可下载安装包，`macos` 任务停留在 `queued` 等待 Mac 节点上线 | Mac 节点上线后自动认领补齐 `macos` 交付物 |

### 9. 部署与回滚方案
1. **迁移兼容性**：`0004_external_storage_and_platforms.sql` 全部为 `ADD COLUMN IF NOT EXISTS ... DEFAULT ...`，支持控制面零停机滚动升级。
2. **发布顺序**：
   - Step 1：配置 Cloudflare R2 / MinIO Bucket 与生命周期规则（未完成 Multipart 24h 自动清理、旧构建 30 天清理），并在 `agentrib` 注入 `SMITHARNESS_S3_*` 环境变量；
   - Step 2：发布新版 `server` 二进制；
   - Step 3：在 Windows GPU 节点（Win64/Android）与 macOS 节点（macOS）安装 UE 5.9 + Git LFS + `ffmpeg`，升级 `agent` 并执行 `smitharness-agent check` 验证 `engines.unreal.available=true` 与 `mcp_ready=true`；
   - Step 4：发布新版 `console` 静态包。
3. **回滚方案**：未启用 S3 时 `local` 存储路径与 Godot / Smitharness Engine 全链路不受任何影响；若 UE 管道异常可直接下线 UE 节点或切回旧版二进制，零数据破坏。

---

## Part C · 验收规范（Acceptance & Verification）

### 10. 需求—验收追踪矩阵（Acceptance Matrix）

| 验收项 | 对应需求 | 测试层级 | 验证步骤与断言标准 | 状态 |
| :--- | :--- | :--- | :--- | :--- |
| `AC-01` | `FR-01, NFR-01` | Go 单元测试 (`go test -race`) | 验证纯 Go AWS SigV4 单次 PUT、Multipart 签名与 GET 下载签名与标准测试向量一致，二进制无重型 SDK 引入（Ubuntu Go 1.22.2 `-race` 实跑通过） | [x] |
| `AC-02` | `FR-02, FR-03` | Go 集成测试（Mock S3） | 走通 `CreateMultipartUpload -> PresignUploadPart -> HTTP PUT -> CompleteMultipartUpload -> AbortMultipartUpload`（`s3presign_test.go` 实跑通过）与控制面 `presign`/`commit`/`download-url` 路由编译通过 | [x] |
| `AC-03` | `FR-04` | Go 单元测试 (`models_test.go`) | 构造 Win64 节点与 macOS 节点，`NodeSupportsEnginePlatform` 验证 `win64` 仅匹配 Win64 节点、不误匹配 `macos`（Ubuntu Go 1.22.2 `-race` 实跑通过） | [x] |
| `AC-04` | `FR-05` | Python 单测 (`pytest`) | `test_persistent_merge_queue_preserves_ue_caches_on_merge_and_rollback` 实跑通过：正常 FF-Merge、失败保留 `wip/<task_id>` 且回滚后 `Intermediate/` 与 `DDC/` 热缓存完好 | [x] |
| `AC-05` | `FR-06, NFR-02` | Python 单测 (`pytest`) | `test_unreal_5_9_adapter_probe_mcp_bootstrap_and_scorecard` 实跑通过：UE 5.9 探活、`mcp_ready=true`、`.mcp.json` 写入与 `UNREAL_MCP_URL` 注入 | [x] |
| `AC-06` | `FR-07` | 实机 UE 5.9 节点验证 | 在真实 `mac-mini`（Apple M5 Pro + UE 5.9.0 CL-61469031 + Xcode 27.3）对 `templates/unreal-5-starter/` 执行 `UnrealEngineAdapter.verify_project()`（31.5s 全绿：UBT C++ 编译 + `smitharness_validate.py` + `Project.Smitharness.Smoke` Automation 测试 `index.json`）及实时官方 `unreal-mcp 5.9.0`（`http://127.0.0.1:8000/mcp`，`initialize`/`tools/list`/`list_toolsets` HTTP 200，注册 `init_unreal.SmitharnessToolset`） | [x] |
| `AC-07` | `FR-08` | 实机 UE 5.9 节点端到端 | 在真实 UE 5.9.0 + `agentrib` Garage v2.6.0 S3 环境下执行 `RunUAT BuildCookRun` macOS 原生打包（110.4s，产出 `123.85 MiB` `src-macos.zip`）并从 `mac-mini` 按 64 MiB 分片 Multipart 直传至 `https://smitharness.agentrib.com/smitharness-builds/`（25.56s）+ `CompleteMultipartUpload` + 预签名 GET 流式 SHA-256 校验完全一致（控制面常驻内存 `12.2 MiB`） | [x] |
| `AC-08` | `FR-09` | 模板与技能回归 (`pytest`) | `templates/unreal-5-starter/` Bootstrap 验证通过（含 `Game.uproject`、`.gitattributes` LFS、`init_unreal.py`、Automation 测试） | [x] |
| `AC-09` | `FR-10` | Console 构建 | `pnpm typecheck && pnpm build` 通过；支持多选 UE 平台、节点 MCP/平台徽章、限时下载与内嵌 MP4 录屏播放器 | [x] |
| `AC-10` | `NFR-03, NFR-04` | 安全与回归测试 | 全仓 `go test -v -race ./...`（6 包全绿）、`pytest -v`（16 passed）、`engine`（7 passed）、`console`（build PASS）全部通过 | [x] |

### 11. 完成定义（Definition of Done · DoD）
- [x] `ADR-010` 与 `SPEC-005` 评审通过并更新为 `Accepted` / `Verified`。
- [x] `go test -v -race ./...`、`pytest -v`、`engine` (`pnpm typecheck && pnpm test && pnpm build`)、`console` (`pnpm typecheck && pnpm build`) 全部通过。
- [x] 已在真实 Apple Silicon M5 Pro 算力节点（UE 5.9.0 + Xcode 27.3 + Metal Toolchain 27C47）与 `agentrib` 外置 S3（Garage v2.6.0）完成「心跳探活 → 官方 MCP 实机启动与自定义 `SmitharnessToolset` 注册 → UBT C++ 编译 + Python 校验 + Automation 测试 → `RunUAT BuildCookRun` macOS 原生打包（123.85 MiB）→ 64 MiB 分片直传与预签名下载 SHA-256 校验」全链路实机验收。
- [x] 同步更新 `docs/architecture.md`、`docs/data-model.md` 与 `docs/deployment.md`。
