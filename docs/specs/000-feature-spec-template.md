# SPEC-NNN: <复杂功能名称>

- **状态**：`Draft` | `In Review` | `Approved` | `Implemented` | `Verified` | `Deprecated`
- **负责人**：<Owner>
- **创建 / 更新日期**：YYYY-MM-DD
- **关联 ADR**：[ADR-XXX](../adr/XXX.md)
- **影响范围**：`server/` | `agent/` | `console/` | `skills/` | `deploy/`

---

## Part A · 需求规格（Requirements）

### 1. 背景与问题陈述
简述当前痛点、真实故障案例或业务瓶颈，解释为什么现在需要做这个功能。

### 2. 目标与量化成功指标（Goals & Metrics）
- **目标 1**：可量化指标（例如：单次推理耗时 < 60s、内存峰值 ≤ 16 GB、误报率 = 0）。
- **目标 2**：可量化指标。

### 3. 明确非目标（Non-Goals / Out of Scope）
- 明确本期**不做**的范围，防止需求蔓延。

### 4. 功能性需求（Functional Requirements）

| 编号 | 需求描述 | 优先级 | 触发方 |
| :--- | :--- | :--- | :--- |
| `FR-01` | <具体可测试的系统行为> | P0 | 制作人 / 控制面 / Agent |
| `FR-02` | <具体可测试的系统行为> | P1 | ... |

### 5. 非功能性需求（Non-Functional Requirements）

| 编号 | 维度 | 硬性指标 / 约束 |
| :--- | :--- | :--- |
| `NFR-01` | 资源边界 | 控制面 VPS 内存增量 ≤ X MiB；算力节点遵循 24 GB 统一内存上限 |
| `NFR-02` | 多 Agent 平等性 | 必须对 `codex`、`qoder-cn`、`antigravity`、`claude-code` 同等可用 |
| `NFR-03` | 安全与隐私 | 无未鉴权运行态接口暴露；环境变量脱敏剥离 `SMITHARNESS_*` |
| `NFR-04` | 可观测与可回滚 | 完整 Trace/Audit 记录；故障可一键回滚或保留 `wip` 现场 |

---

## Part B · 技术设计（Technical Design）

### 6. 核心流程与交互图（Mermaid）

```mermaid
sequenceDiagram
    participant Caller as 调用方
    participant Service as 核心模块
    Caller->>Service: 请求输入
    Service-->>Caller: 确定性结果
```

### 7. 接口、CLI 与数据契约
- **HTTP API**：列出新增或变更的路径、Method、鉴权方式、请求体与响应体 JSON。
- **CLI 命令**（如适用）：列出 `smitharness-tool` / `smitharness-media` 参数与退出码约定。
- **数据库迁移 / 状态机**（如适用）：列出新增 SQL 迁移文件、列默认值、索引与状态转移表变更。

### 8. 失败模式、降级与恢复策略（Failure Modes）

| 故障场景 | 预期行为 | 恢复路径 |
| :--- | :--- | :--- |
| 上游 CLI 额度耗尽 / 超时 | 标记失败并保留 `wip/<task_id>` | 切换 Agent 或额度重置后点击重试 |
| 门禁校验不通过 | 拒绝合入 `main`，返回精确错误明细 | 修正后重跑门禁 |
| 网络代理异常 | 走确定性重试或明确报错退出 | 检查代理配置与 `NO_PROXY` |

### 9. 部署与回滚方案
1. 迁移兼容性说明（支持零停机滚动升级）。
2. 发布顺序（例如：先 `server` → 再 `agent` → 最后 `console`）。
3. 回滚步骤（二进制回退 / 技能版本回退 / 开关关闭）。

---

## Part C · 验收规范（Acceptance & Verification）

### 10. 需求—验收追踪矩阵（Acceptance Matrix）

| 验收项 | 对应需求 | 测试层级 | 验证步骤与断言标准 | 状态 |
| :--- | :--- | :--- | :--- | :--- |
| `AC-01` | `FR-01` | 单元测试 (`go test` / `pytest`) | 给定输入 X，断言输出 Y 与状态转移合法 | [ ] |
| `AC-02` | `FR-02` | 集成/冒烟测试 | 在真实算力节点运行端到端链路，断言产物与日志无错 | [ ] |
| `AC-03` | `NFR-01..04` | 构建与安全回归 | `go test -v -race ./...`、`pytest`、`pnpm typecheck && pnpm build` 全绿 | [ ] |

### 11. 完成定义（Definition of Done · DoD）
- [ ] 代码已合入 `main` 且遵循 `AGENTS.md`（无硬编码业务角色、无脆弱提示词兜底）。
- [ ] `go test -v -race ./...`、`pytest`、`pnpm typecheck && pnpm build` 全部通过。
- [ ] 关联文档（`docs/architecture.md`、`docs/data-model.md`、`docs/adr/`）已同步更新。
- [ ] 生产环境（`agentrib` + 算力节点）完成冒烟验证并记录证据。
