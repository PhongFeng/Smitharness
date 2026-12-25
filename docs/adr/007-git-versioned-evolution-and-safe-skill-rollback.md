# ADR-007: Git 版本化项目记忆、结构化经验与可回滚技能进化机制

- **状态**：`Accepted`
- **日期**：2026-12-25
- **关联模块**：`agent/smitharness/evolution/memory.py`、`agent/smitharness/evolution/skills.py`、`agent/smitharness/kernel/loop.py`、`console/src/pages/EvolutionPage.tsx`

---

## 1. 背景与问题

大多数编码 Agent 在会话结束后即遗忘项目规范与历史踩坑，下一轮迭代重复犯同类错误（如重复引入 Godot 退出资源泄漏或错误骨骼朝向）；另一方面，若允许 Agent 无审批、无备份地静默改写系统提示词/技能文档，一次错误反思就会永久污染后续所有任务（Prompt Drift）。

## 2. 决策驱动因素

- 进化成果（记忆、经验、技能补丁、评分历史）必须透明可审查，且随游戏项目一起受 Git 版本控制。
- 技能进化必须经过确定性结构检查与制作人显式审批，并支持一键回滚到历史版本。
- 进化效果需要可量化追踪（按 `discipline × agent` 聚合一次通过率与平均耗时）。

## 3. 备选方案

1. **向量数据库隐式记忆（黑盒 RAG）**：缺乏确定性审计视图，难以排查哪条脏记忆导致回归。
2. **全自动静默覆写全局 `SKILL.md`**：风险极高，错误经验会跨项目扩散。
3. **Git 版本化结构化记忆 + 审批制版本化技能补丁 + 一键回滚 + 学科基准看板（选定）**。

## 4. 最终决策

1. **项目级 Git 版本化记忆与经验库**：
   - `.smitharness/memory.md`（受控压缩在 `≤ 3500` 字符内）：作为每个任务上下文的长期项目架构与约定摘要。
   - `.smitharness/lessons.jsonl`：记录 `discipline` / `agent` / `symptom` / `root_cause` / `resolution` / `check_rule` 六元组结构化经验，并同步落库至 PostgreSQL `lessons` 表供跨里程碑检索。
   - `.smitharness/evals/<run_id>.json`：归档每次构建的完整 Scorecard JSON，构建可追溯的质量演进曲线。
2. **受控技能进化提案（`EvolutionProposal`）**：
   - `reflect` 任务结合 Scorecard、美学缺陷与制作人试玩反馈提出具体 `skill_name` + `diff_patch` + `rationale`。
   - 入库前先执行 `SkillManager.evaluate_proposal_smoke()` 确定性检查（长度有界 `20..4000` 字符、包含可执行规则动词）。
   - 仅在制作人于控制台「进化与评测」页面显式点击**批准**后，才写入 `.smitharness/skills/<skill>/SKILL.md` 并将旧版备份至 `history/v<N>.md`（附 `meta.json`）；制作人随时可触发 `rolled_back` 一键回滚。
3. **跨学科基准评测（`GET /api/v1/evolution/benchmarks`）**：按 `discipline × agent` 实时统计总运行次数、成功数、一次通过率与平均耗时，客观衡量技能进化与平台调优收益。

## 5. 影响与权衡

### 正面收益
- 实战《铁人海岸》4 轮 `Reflect` 累计沉淀 21 条高信号经验，直接指导后续里程碑消除退出泄漏与动画瑕疵，且全程零 Prompt 漂移事故。
- 人类开发者可直接阅读和手改仓库内的 `.smitharness/memory.md`，人机共享同一套真实文档源。

### 负面成本与缓解措施
- 长期迭代后 `lessons.jsonl` 条目增长 → 上下文装配层仅注入最近高相关条目并控制 `memory.md` 字符上限，避免上下文膨胀。

## 6. 落地验证与关联代码

- 记忆与技能管理：[memory.py](../../agent/smitharness/evolution/memory.py)、[skills.py](../../agent/smitharness/evolution/skills.py)
- 控制台进化看板：[EvolutionPage.tsx](../../console/src/pages/EvolutionPage.tsx)
- 单元测试：`agent/tests/test_agent_e2e.py::test_skill_manager_apply_and_rollback`
