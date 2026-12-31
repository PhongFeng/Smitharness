# Smitharness 系统架构设计文档（C4 模型与运行视图）

> 本文档基于 **C4 Model（Context / Container / Component）**、**显式状态机** 与 **核心交互时序**，完整描述 Smitharness 当前生产版本的系统边界、容器职责、内部组件与运行契约。
>
> 配套文档：[领域类图](domain-class-diagram.md) · [数据库 ER 图与字典](data-model.md) · [ADR 架构决策库](adr/README.md) · [复杂功能规格与验收规范](specs/README.md)

---

## 1. 系统定位与核心原则

Smitharness 是一个 **AI 原生、多模态、可进化的游戏开发 Agent 平台**，采用「轻量控制面 + 算力节点极简内核 + 确定性验证 Harness + Git 驱动演进」架构：

1. **极简 AI 原生内核**：算力节点仅保留 `Observe → Plan → Act/Delegate → Verify → Reflect` 透明主循环，无硬编码游戏业务角色。
2. **确定性工作下沉 Harness**：Git Worktree / 持久化热缓存合并队列、Blender 5.3 PBR / 骨骼 / 8 帧动作表门禁、音频响度 / 频谱图门禁、多引擎无头校验与构建（自研 AI Native 引擎 **Smitharness Engine**、**Godot 4** 与 **Unreal Engine 5.9**）、Chrome WebGL / Semantic QA 及 UE 实机截屏录屏，全部由确定性代码强制执行。
3. **四款一级子 Agent 平等协同**：**Codex CLI (`codex`)**、**Qoder CN CLI (`qoder-cn`)**、**Antigravity CLI (`antigravity` / `agy`)**、**Claude Code CLI (`claude-code` / `claude`)** 共享同一套 `smitharness-tool`、`smitharness-media`、按需 MCP（Blender MCP / UE 5.9 官方 MCP）与版本化 `skills/`。
4. **低资源生产拓扑**：控制面（Go + PostgreSQL + Nginx + 自建低内存 Garage S3）稳定运行在 `1.6 GiB RAM` 共享 VPS（Go 进程常驻内存 ~2–12 MiB，大产物经纯 Go SigV4 预签名直传直下）；本地 AI 多模态模型（ACE-Step 1.5、TangoFlux、mflux、Hunyuan3D-2.1-mlx）通过文件锁在算力节点以隔离临时子进程串行执行，严守 24 GB 统一内存边界。

---

## 2. C4 Level 1 — 系统上下文图（System Context）

```mermaid
C4Context
    title Smitharness System Context (C4 Level 1)

    Person(producer, "制作人 / 研发操作员", "制定里程碑目标、审批计划 DAG、在线试玩 3D WebGL 构建、提交反馈并审批技能进化")
    Person(visitor, "外部访客", "浏览对外产品官网（零运行态数据暴露）")

    System(smitharness, "Smitharness 平台", "AI 原生、多模态、可进化的游戏开发 Agent 平台（官网 + 控制台 + 控制面 + 算力节点 Agent）")

    System_Ext(github, "GitHub", "每款游戏独立的代码与资产 Git 仓库托管（SSH 推送 + Fine-grained PAT 自动建仓）")
    System_Ext(subagents, "一级协作 Agent CLI 生态", "Codex CLI / Qoder CN CLI / Antigravity CLI / Claude Code CLI 及其上游模型服务")
    System_Ext(hf, "HuggingFace 模型与动捕源", "开源音频/3D 模型权重（ACE-Step 1.5 / TangoFlux / mflux / Hunyuan3D-MLX）与 CMU 光学动捕库")

    Rel(visitor, smitharness, "浏览静态产品介绍", "HTTPS")
    Rel(producer, smitharness, "管理项目、审批里程碑、实时追踪、在线试玩与反思进化", "HTTPS / REST / SSE")
    Rel(smitharness, github, "自动建仓、拉取 main、Merge Queue 推送提交与进化记忆", "HTTPS API / SSH")
    Rel(smitharness, subagents, "委派编码/建模/音频/规划/复盘与多模态评审任务", "CLI Stream JSON")
    Rel(smitharness, hf, "首次按需缓存开源权重与 CMU BVH 动捕片段", "HTTPS (Proxy-aware)")
```

---

## 3. C4 Level 2 — 容器架构图（Container Architecture）

```mermaid
C4Container
    title Smitharness Container Architecture (C4 Level 2)

    Person(producer, "制作人 / 操作员", "桌面浏览器")

    System_Boundary(vps, "控制面服务器 (Ubuntu VPS · 1.6 GiB RAM)") {
        Container(nginx, "Nginx 反向代理", "Nginx + TLS", "托管静态官网 / 与控制台 /console/，反代 /api/v1/* 与 /play/*")
        Container(site, "对外官网", "Static HTML / CSS", "https://smitharness.agentrib.com/ 纯静态产品展示")
        Container(console, "研发控制台 SPA", "Vite + React + TypeScript", "/console/ 登录鉴权、项目管理、里程碑工作台、试玩与进化面板")
        Container(server, "Control Plane Server", "Go 1.22+ 单二进制", "纯函数状态机、任务租约调度、REST/SSE API、Artifact 存储与 /play/{ticket}/ ZipFS 分发")
        ContainerDb(pg, "PostgreSQL", "PostgreSQL 16", "持久化节点、项目、里程碑、任务、运行轨迹、构建评分卡、经验与技能提案")
        ContainerDb(disk, "Artifact 对象目录 + Garage S3", "Local Disk + Garage v2.6", "按 SHA-256 索引存储 WebGL 构建包 ZIP 与多模态预览；大体积 UE 原生构建经 Garage S3 (/smitharness-builds/) 预签名直传直下")
    }

    System_Boundary(node, "算力节点 (Apple Silicon macOS · 24 GB Unified RAM)") {
        Container(agent, "Smitharness Agent Daemon", "Python 3.12 (LaunchAgent)", "心跳上报、任务认领、Observe-Plan-Act-Verify-Reflect 循环与 Git 合并队列")
        Container(worktrees, "游戏仓库与隔离 Worktree", "Git Repos + Worktrees", "每款游戏独立仓库（docs/ art/ audio/ ui/ game/ .smitharness/）")
        Container(tools, "确定性多引擎与验证工具链", "Smitharness Engine / Godot 4 / UE 5.9 / Blender 5.3 / Chrome / MCP", "EngineAdapter 抽象：TS 无头仿真与打包、Godot WebGL、UE 5.9 UBT/RunUAT/官方 MCP、PBR/8 帧表与自动化 QA")
        Container(media, "本地隔离 AI 多模态引擎", "3 个独立 uv venv + media.lock", "ACE-Step 1.5 (BGM) / TangoFlux 515M (SFX) / mflux + Hunyuan3D-2.1-mlx (3D PBR) / BVH 动作库")
        Container(clis, "一级子 Agent CLI 池", "codex / qoder-cn / agy / claude", "沙箱隔离执行具体学科任务，共享 smitharness-tool 与 smitharness-media")
    }

    System_Ext(github, "GitHub 远端仓库", "每款游戏独立仓库")

    Rel(producer, nginx, "访问官网/控制台/试玩", "HTTPS")
    Rel(nginx, site, "路由 /")
    Rel(nginx, console, "路由 /console/")
    Rel(nginx, server, "反代 /api/v1/* 与 /play/*")
    Rel(console, server, "Bearer Token 鉴权调用 REST 与 SSE 流", "HTTPS")
    Rel(server, pg, "事务读写状态机与元数据", "pgx/v5")
    Rel(server, disk, "读写 Artifact 与零解压流式托管 ZIP", "POSIX FS")

    Rel(agent, server, "心跳、认领任务、上报 SSE 事件、上传产物与提交完成", "HTTPS (Node Token)")
    Rel(agent, clis, "委派规划/研发/复盘与美学评审任务", "Subprocess Stream JSON")
    Rel(agent, tools, "执行硬门禁校验与 WebGL 实机 QA", "CLI / Headless")
    Rel(clis, media, "调用 smitharness-media 串行生成本地音画与动捕资产", "CLI + flock")
    Rel(agent, worktrees, "创建隔离 Worktree、自动 Rebase 与 FF Merge", "Git")
    Rel(worktrees, github, "自动建仓与推送 main", "SSH / HTTPS")
```

---

## 4. C4 Level 3 — 核心容器组件图（Component Architecture）

### 4.1 控制面服务器（`server/` · Go）

```mermaid
C4Component
    title Control Plane Server Components (C4 Level 3 - server/)

    Container(console, "Console SPA", "React", "操作员请求")
    Container(agent, "Smitharness Agent", "Python", "节点心跳与任务认领")
    ContainerDb(pg, "PostgreSQL", "DB", "状态与元数据")
    ContainerDb(disk, "Artifact Dir", "FS", "构建与预览文件")

    Container_Boundary(go_srv, "smitharness-server (Go)") {
        Component(httpapi, "httpapi.Server", "net/http", "路由分发、Operator/Node 恒定时间 Bearer 鉴权、SSE 事件流推送、128 MiB 产物上传")
        Component(sm, "statemachine", "Pure Functions", "Task 10 态与 Milestone 8 态白名单转移表、终态依赖判定")
        Component(store, "store.Store", "pgxpool", "事务化认领（FOR UPDATE SKIP LOCKED + Lease）、DAG 下游自动解锁、构建与反馈落库")
        Component(playfs, "play.ZipFS", "archive/zip", "基于签名 PlayTicket 从磁盘 ZIP 直接安全托管 WebGL 静态资源（防目录穿越）")
        Component(domain, "domain", "Structs & Enums", "LifecyclePhase / TaskKind / Discipline / AgentID 与核心实体契约")
    }

    Rel(console, httpapi, "Operator API / SSE / /play/{ticket}/")
    Rel(agent, httpapi, "Node API (heartbeat/claim/events/artifacts/complete)")
    Rel(httpapi, store, "读写持久化状态")
    Rel(httpapi, playfs, "校验票据并流式返回构建文件")
    Rel(store, sm, "每次状态迁移前强制校验")
    Rel(store, domain, "序列化与领域模型校验")
    Rel(store, pg, "SQL 事务与自动迁移")
    Rel(httpapi, disk, "写入上传产物")
    Rel(playfs, disk, "按需读取 ZIP 内 WebGL 文件")
```

### 4.2 算力节点 Agent（`agent/` · Python 3.12）

```mermaid
C4Component
    title Smitharness Agent Components (C4 Level 3 - agent/)

    Container(server, "Control Plane Server", "Go", "REST 控制面")
    Container(clis, "Subagent CLIs", "CLI", "codex / qoder-cn / agy / claude")
    Container(engines, "Local Engines", "Apps & MLX", "Godot / Blender / Chrome / Media Envs")

    Container_Boundary(py_agent, "smitharness-agent (Python 3.12)") {
        Component(client, "ControlPlaneClient", "httpx", "节点令牌鉴权、心跳续租、长连接重试与 Artifact 分块上传")
        Component(loop, "SmitharnessAgent (Kernel)", "kernel/loop.py", "主循环分发 bootstrap/plan/execute/verify/reflect 与学科硬门禁编排")
        Component(ctx, "Context Assembler", "kernel/context.py", "聚合仓库文档、memory.md、最近经验、技能库与工具链提示词")
        Component(brain, "Brain (CLI / OpenAI)", "kernel/brain.py", "双模式结构化 JSON 推理接口（默认零 Key 复用登录态 CLI）")
        Component(adapters, "Subagent Adapters", "subagents/*", "统一探活、配额解析、代理继承、脱敏环境变量与流式事件解析")
        Component(mq, "Git MergeQueue", "gitops/merge_queue.py", "项目级互斥锁、Worktree 生命周期、Rebase/FF-Merge、失败自动保底 wip/{task_id}")
        Component(harness, "Deterministic Harness", "harness/*", "smitharness-tool 校验套件与 smitharness-media 本地 AI 多模态引擎封装")
        Component(evo, "Evolution Engine", "evolution/*", "Scorecard v2 评分卡、独立美学评审器 Critic、项目记忆、经验与技能版本回滚管理")
    }

    Rel(loop, client, "轮询任务、上报 Trace、提交结果")
    Rel(loop, ctx, "组装上下文 Prompt")
    Rel(loop, brain, "驱动 Plan / Reflect / Aesthetic Critic")
    Rel(brain, adapters, "CLIBrain 复用只读子 Agent")
    Rel(loop, adapters, "Execute 委派读写子 Agent")
    Rel(adapters, clis, "执行流式子进程")
    Rel(loop, mq, "隔离分支、合入 main 与推送")
    Rel(loop, harness, "执行学科门禁与全量 Verify")
    Rel(loop, evo, "计算评分卡、沉淀记忆与管理技能补丁")
    Rel(harness, engines, "无头调用 Godot/Blender/Chrome/MLX/MPS")
```

---

## 5. 显式状态机（严格对应 `server/internal/statemachine/transitions.go`）

### 5.1 Milestone 生命周期状态机

```mermaid
stateDiagram-v2
    [*] --> draft
    [*] --> planning: CreateMilestone (自动入队 plan 任务)

    draft --> planning
    draft --> awaiting_approval
    draft --> archived

    planning --> awaiting_approval: plan 任务成功产出 plan_draft
    planning --> draft
    planning --> archived

    awaiting_approval --> active: 制作人审批 DAG (自动推进 project.phase)
    awaiting_approval --> planning: 重新规划 / 重试 plan 任务
    awaiting_approval --> archived

    active --> verifying: 进入末尾 verify 任务
    active --> ready_for_review: 按需/自动 verify 构建产出
    active --> archived

    verifying --> ready_for_review: Build 产出并供试玩
    verifying --> active: 返工迭代
    verifying --> archived

    ready_for_review --> completed: 制作人确认结项 (自动取消遗留 pending/queued)
    ready_for_review --> active: 同里程碑追加迭代
    ready_for_review --> archived

    completed --> archived
    archived --> [*]
```

### 5.2 Task 状态机与依赖解锁规则

```mermaid
stateDiagram-v2
    [*] --> pending: DAG 存在未完成上游依赖
    [*] --> queued: 无依赖 / 依赖已全部终态完成

    pending --> queued: dependencies_satisfied
    pending --> cancelled: 里程碑结项自动清理

    queued --> claimed: Node Claim (SKIP LOCKED + Lease)
    queued --> cancelled

    claimed --> running: Agent 启动 Run
    claimed --> queued: 租约过期自动重排
    claimed --> failed
    claimed --> cancelled

    running --> verifying: 执行完成进入学科硬门禁
    running --> merged: 代码/资产类任务通过门禁并合入 main
    running --> succeeded: plan/verify/reflect 等非合入类成功
    running --> failed: CLI 异常/超时/门禁拒收 (保存 wip 分支)
    running --> blocked
    running --> queued: 租约过期自动重试
    running --> cancelled

    verifying --> merged
    verifying --> succeeded
    verifying --> failed
    verifying --> blocked
    verifying --> cancelled

    failed --> queued: 制作人点击重试 (retry)
    failed --> blocked
    failed --> cancelled

    blocked --> queued: 解除阻塞
    blocked --> cancelled

    cancelled --> queued: 手动重跑

    merged --> [*]: IsTaskTerminalDone = true
    succeeded --> [*]: IsTaskTerminalDone = true
```

---

## 6. 端到端闭环时序图（Plan → Execute → Verify → Playtest → Reflect）

```mermaid
sequenceDiagram
    autonumber
    actor Producer as 制作人 (Console)
    participant Server as Control Plane (Go + PG)
    participant Agent as Smitharness Agent (mac-mini)
    participant CLI as 一级子 Agent CLI
    participant Media as smitharness-media / Harness
    participant Git as 游戏 Git 仓库 (main)

    Producer->>Server: POST /projects/{id}/milestones (设定目标与阶段)
    Server-->>Agent: Claim plan 任务 (kind=plan)
    Agent->>Git: 读取 memory.md / lessons.jsonl / docs/
    Agent->>CLI: CLIBrain 只读规划 (输出严格 JSON DAG)
    Agent->>Server: 回传 plan_draft (Milestone -> awaiting_approval)

    Producer->>Server: 审阅/调整 DAG 并 POST /milestones/{id}/approve
    Server->>Server: 展开 Task DAG + 自动追加末尾 verify 任务

    loop 按依赖顺序执行每个 execute 任务
        Agent->>Server: POST /node/claim (获取带 Lease 的 Run)
        Agent->>Git: MergeQueue.create_worktree(main)
        Agent->>CLI: 委派学科任务 (附带技能/记忆/工具路径)
        opt 音画与 3D 生产任务
            CLI->>Media: smitharness-media (media.lock 串行运行 MLX/MPS/Blender)
            Media-->>CLI: 返回优化后资产 + 频谱图/四视图/8 帧动作表
        end
        Agent->>Media: 执行学科确定性硬门禁 (PBR / Audio DSP / Godot Headless)
        alt 门禁通过
            Agent->>Git: MergeQueue Rebase + FF-Merge + Push main
            Agent->>Server: 上报 merged_sha 与预览产物，解锁下游任务
        else 非门禁异常/额度耗尽
            Agent->>Git: save_wip_branch -> wip/{task_id}
            Agent->>Server: 标记 failed (保留可恢复现场)
        end
    end

    Agent->>Server: Claim verify 任务 (全量验收)
    Agent->>Media: Blender PBR + 8 帧表 + Audio 频谱 + Godot 无头 + WebGL 导出 + Chrome QA
    opt 非按需快速验证 (sequence != 998)
        Agent->>CLI: 运行独立 Multimodal Aesthetic Critic (Scorecard v2)
    end
    Agent->>Server: 上传 WebGL ZIP + 预览产物 + Scorecard，记录 .smitharness/evals/*.json
    Producer->>Server: POST /builds/{id}/play-ticket 并在 /play/{ticket}/ 在线试玩
    Producer->>Server: POST /builds/{id}/feedback (评分、结项与触发 Reflect)
    Agent->>Git: 执行 reflect 任务，更新 memory.md / lessons.jsonl 并提交技能提案
```

---

## 7. 关键安全、资源与可靠性边界

| 维度 | 设计约束与实现机制 |
| :--- | :--- |
| **零公开运行态数据** | 官网 `/` 纯静态；`/console/` 未登录直接展示登录页；除 `/healthz` 外所有 `/api/v1/*` 强制 Operator/Node Bearer 常量时间校验；`/play/{ticket}/` 使用限时签名令牌、不透明源沙箱 CSP（无 `allow-same-origin`）与防路径穿越 ZipFS；本地/外置构建下载使用 HMAC 限时签名或 S3 SigV4 预签名 URL。 |
| **凭证脱敏与代理兼容** | `sanitized_env()` 在派生任何第三方 CLI 或媒体子进程前剥离全部 `SMITHARNESS_*` 密钥，同时继承系统代理并将 `localhost/127.0.0.1` 加入 `NO_PROXY` 保障本地 Blender MCP 直连。 |
| **共享 1.6 GiB VPS 约束** | Go 控制面单二进制 + `pgxpool` 轻量连接池，不加载任何重型运行库或常驻解压缓存；WebGL 试玩包按需从 ZIP 流式读取。 |
| **算力节点 24 GB 内存保护** | 所有本地 AI 多模态模型运行在 3 个隔离 `uv` 虚拟环境的**临时子进程**中，通过 `~/.smitharness/media.lock` 文件锁强制串行，推理结束即彻底释放显存与统一内存，不与 Godot / Blender / Chrome 或同机其他应用冲突。 |
| **工作树防丢失机制** | 执行任务因超时、崩溃或 CLI 额度触顶中止时，自动调用 `MergeQueue.save_wip_branch()` 将工作树现场保存至 `wip/<task_id>`，防止长任务心血被清理。 |
