# ADR-003: 每款游戏独立 Git 仓库与自动合并队列

## 决策
1. 每款游戏拥有独立 GitHub 仓库，集中管理 `docs/product/`、`docs/tech/`、`art/`、`audio/`、`ui/`、`game/` 与 `.smitharness/`（项目记忆、经验与评分卡）。
2. 所有修改均在独立 `git worktree` 中进行；通过学科 Harness 硬门禁后，由项目级串行 **Merge Queue** 自动 rebase 到最新 `main`、fast-forward 合并并推送至远端，支持跨里程碑持续迭代与标准 Git 交接。
