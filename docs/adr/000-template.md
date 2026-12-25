# ADR-NNN: <决策标题（简短动词短语）>

- **状态**：`Proposed` | `Accepted` | `Deprecated` | `Superseded by ADR-XXX`
- **日期**：YYYY-MM-DD
- **决策者**：Smitharness 核心研发
- **关联模块**：`server/...`、`agent/...`、`console/...`

---

## 1. 背景与问题（Context）

描述当前面临的技术瓶颈、业务诉求或运维约束，明确「如果不做决策会导致什么问题」。

## 2. 决策驱动因素（Decision Drivers）

- 驱动因素 1（例如：内存/成本/延迟边界）
- 驱动因素 2（例如：确定性、可复现、可审计性）
- 驱动因素 3（例如：多 Agent 兼容性与扩展成本）

## 3. 备选方案（Considered Options）

1. **方案 A**：简述思路与优缺点。
2. **方案 B**：简述思路与优缺点。
3. **方案 C**（可选）：简述思路与优缺点。

## 4. 最终决策（Decision）

明确选定方案、关键契约、架构边界与禁止项（Anti-patterns）。

## 5. 影响与权衡（Consequences）

### 正面收益
- 收益 1
- 收益 2

### 负面成本与缓解措施
- 成本 1 → 缓解措施
- 成本 2 → 缓解措施

## 6. 落地验证与关联代码（Verification & Links）

- 核心代码路径：`...`
- 自动化测试：`go test -v -race ./...` / `pytest` / `pnpm typecheck && pnpm build`
- 关联 Spec / 文档：`docs/specs/...`
