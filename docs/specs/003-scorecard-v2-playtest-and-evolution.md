# SPEC-003: Scorecard v2 双轨评测、签名试玩分发与持续进化闭环

- **状态**：`Verified`
- **关联 ADR**：[ADR-006](../adr/006-deterministic-scorecard-and-multimodal-critic.md)、[ADR-007](../adr/007-git-versioned-evolution-and-safe-skill-rollback.md)
- **覆盖模块**：`agent/smitharness/evolution/`、`server/internal/play/zipfs.go`、`server/internal/httpapi/server.go`、`console/src/pages/BuildsPlaytestPage.tsx`、`console/src/pages/EvolutionPage.tsx`

---

## Part A · 需求规格（Requirements）

### 1. 背景与问题
游戏研发既需要客观可重复的工程上线门禁，也需要直觉化的美学审视、零门槛的浏览器实机试玩，以及把「试玩反馈与故障根因」沉淀为下轮迭代能力的自进化机制。本规格定义从构建验收（Verify）、在线试玩（Playtest）到反思进化（Reflect）的完整契约。

### 2. 目标与量化指标
- **工程硬门禁透明可量化**：0–100 分 5 维权重清晰，任何维度不达标均给出精确文件/断言证据。
- **美学盲区可暴露**：独立多模态美学评审器覆盖画面/动作/音频/UI 四维并列出具体缺陷，同时故障优雅降级不阻断健康构建。
- **零额度按需验证可用**：随时可不消耗任何 LLM 配额触发完整确定性验证并签发可玩构建。
- **安全试玩与可控进化**：试玩 URL 带 2 小时有效期随机令牌且防路径穿越；技能补丁经结构冒烟检查与制作人审批后生效，并支持一键回滚。

### 3. 非目标
- 不向未登录访客开放构建列表、评分卡或试玩入口。
- 不允许在未经制作人审批的情况下自动覆写全局 `skills/` 目录。

### 4. 功能性需求

| 编号 | 需求描述 | 优先级 |
| :--- | :--- | :--- |
| `FR-01` | `verify` 任务依次执行 Blender PBR+8 帧表（15 分）、Audio DSP+频谱图（15 分）、Godot 无头导入测试（25 分）、单线程 WebGL 导出（20 分）与 Chrome `.smitharness/qa_script.json` 实机交互回归（25 分），归档 `.smitharness/evals/<run_id>.json` 至 Git `main`。 | P0 |
| `FR-02` | 常规里程碑 `verify` 在工程导出成功后执行独立多模态 `Aesthetic Critic`（`visual_world` / `character_motion` / `audio_quality` / `ui_clarity` 各 25 分 + `defects[]`），写入 `scorecard.aesthetic_review`；按需快速验证（`POST /api/v1/projects/{id}/verify`，`sequence=998`）自动跳过此步实现零 LLM 额度消耗。 | P0 |
| `FR-03` | `POST /api/v1/builds/{id}/play-ticket` 生成 32 位随机令牌（默认 2 小时过期），`GET /play/{ticket}/{path...}` 通过 `play/zipfs.go` 直接从磁盘 ZIP 流式返回 WebGL 文件并拒绝 `..` 路径穿越。 | P0 |
| `FR-04` | 控制台 `BuildsPlaytestPage` 展示工程 5 维进度条、多模态美学评分与缺陷清单、WebGL 实机截屏、3D 四视图、8 帧动作表、音频播放器与频谱图，并支持一键打开试玩、提交 1–5 分反馈、结项里程碑与触发 `reflect`。 | P0 |
| `FR-05` | `reflect` 任务结合 Scorecard 与制作人反馈更新 `.smitharness/memory.md`（≤ 3500 字符）、追加 `.smitharness/lessons.jsonl`，并对每条技能优化提案执行 `evaluate_proposal_smoke()` 后提交 `EvolutionProposal`。 | P1 |
| `FR-06` | 控制台 `EvolutionPage` 展示跨学科基准（`GET /api/v1/evolution/benchmarks`）、经验库与技能提案列表，支持审批生效（备份 `history/v<N>.md`）与一键回滚（`rolled_back`）。 | P1 |

### 5. 非功能性需求
- `NFR-01`：单次 WebGL 构建包体积硬门禁 `≤ 35 MB`；Artifact 上传单文件上限 `128 MiB`。
- `NFR-02`：`/play/{ticket}/` 零磁盘临时解压，内存占用与并发访问量解耦。
- `NFR-03`：`Aesthetic Critic` 超时或遇配额报错时必须捕获异常并返回 `enabled=false, skipped_reason=...`，绝不导致工程 100 分构建失败。

---

## Part B · 技术设计（Technical Design）

### 6. 双轨评测与进化闭环图

```mermaid
flowchart TB
    V["verify 任务启动"] --> H1["Blender PBR + 四视图 + 8帧动作表 (15分)"]
    H1 --> H2["Audio OGG/WAV + 频谱图 (15分)"]
    H2 --> H3["Godot 无头导入测试 (25分) + WebGL 导出 (20分)"]
    H3 --> H4["Chrome qa_script.json 实机截图与像素差 (25分)"]
    H4 --> CHK{"sequence == 998? (按需零额度验证)"}
    CHK -- "否" --> CRIT["独立 Multimodal Aesthetic Critic (4x25 分 + defects, 异常降级)"]
    CHK -- "是" --> SC["汇总 BuildScorecard + 上传 WebGL ZIP 与预览"]
    CRIT --> SC
    SC --> PLAY["签发限时 /play/{ticket}/ 在线试玩"]
    PLAY --> FB["制作人打分 + 反馈 + 结项"]
    FB --> REF["reflect 任务 -> memory.md + lessons.jsonl + EvolutionProposal"]
    REF --> APP["制作人审批 / 一键回滚 SkillManager"]
```

### 7. 核心接口契约

| 路由 | 鉴权 | 功能说明 |
| :--- | :--- | :--- |
| `POST /api/v1/projects/{id}/verify` | Operator | 入队 `sequence=998` 零 LLM 确定性构建校验任务 |
| `GET /api/v1/builds?project_id=...` | Operator | 查询构建列表与完整 `scorecard` / `previews` |
| `POST /api/v1/builds/{id}/play-ticket` | Operator | 签发 2 小时有效期 `/play/{ticket}/` 试玩链接 |
| `GET /play/{ticket}/{path...}` | PlayTicket | ZipFS 零解压流式分发 WebGL 构建文件 |
| `POST /api/v1/builds/{id}/feedback` | Operator | 记录试玩评分/备注，可选结项里程碑与入队 `reflect` |
| `GET /api/v1/evolution/benchmarks` | Operator | 聚合 `discipline × agent` 通过率与平均耗时 |
| `POST /api/v1/evolution/proposals/{id}/decision` | Operator | 审批（`approved`）、拒绝（`rejected`）或回滚（`rolled_back`）技能提案 |

### 8. 失败模式与安全边界

| 故障场景 | 预期行为 | 保障机制 |
| :--- | :--- | :--- |
| 试玩票据过期或伪造 | 返回 `404` / `401`，不暴露任何文件路径 | `ResolvePlayTicket` 强制校验 `expires_at > NOW()` |
| 试玩 URL 尝试 `../../etc/passwd` | 拒绝访问返回 `404` | `play/zipfs.go` 规范化路径并严格限定 ZIP 条目集合 |
| 美学评审器遭遇 CLI 额度上限 | `aesthetic_review.enabled = false` 并记录 `skipped_reason` | 工程 100 分构建正常入库且可试玩 |
| 审批后的技能补丁引入回归 | 控制台点击回滚恢复至 `history/v<N>.md` | `SkillManager.rollback_project_skill` 原子回写 |

---

## Part C · 验收规范（Acceptance Matrix）

| 验收项 | 对应需求 | 验证方式 | 断言标准 | 状态 |
| :--- | :--- | :--- | :--- | :--- |
| `AC-01` | `FR-01`, `FR-02` | `pytest -v agent/tests/test_agent_e2e.py::test_scorecard_v2_aesthetic_critic_and_media_helpers` | 5 维加权总分、美学评审 JSON 解析、OGG/WAV 验证与频谱图生成全过 | [x] |
| `AC-02` | `FR-03` | `go test -v -race ./internal/play/... ./internal/httpapi/...` | ZipFS 正确读取、防路径穿越与未鉴权 API 401 拦截 100% 通过 | [x] |
| `AC-03` | `FR-04` | `cd console && pnpm typecheck && pnpm build` + 线上实测 | 控制台展示 `bld_0d81763cbfad854a` 100/100 评分、60 份多模态预览并成功打开 `/play/{ticket}/` | [x] |
| `AC-04` | `FR-05`, `FR-06` | `pytest -v agent/tests/test_agent_e2e.py::test_skill_manager_apply_and_rollback` + 实机 4 轮 Reflect | 记忆更新、21 条结构化经验沉淀与技能补丁应用/回滚闭环验证通过 | [x] |
