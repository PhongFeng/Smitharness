# ADR-004: 纯函数显式状态机、租约认领与低内存单二进制控制面

- **状态**：`Accepted`
- **日期**：2026-12-25
- **关联模块**：`server/internal/statemachine/`、`server/internal/store/`、`server/internal/httpapi/`

---

## 1. 背景与问题

控制面服务器部署在与其他服务共享的 **`1.6 GiB RAM` Ubuntu VPS** 上（同机运行 PostgreSQL 与 Nginx），同时需要稳定调度异步长时间运行的算力节点任务、实时流式推送 SSE 轨迹并托管 WebGL 3D 试玩包。如果采用重型消息队列（Redis/RabbitMQ/Celery）或 Python/Node 控制面，既会挤占稀缺内存，也容易在节点断联时出现「僵尸运行中任务」与非法状态覆盖。

## 2. 决策驱动因素

- 控制面进程常驻内存必须严格控制在极低水位（目标 `< 30 MiB` RSS，实测 Go 二进制仅 ~2–5 MiB）。
- 状态迁移必须可静态审计、可单元测试且拒绝任何非法跳转，杜绝硬编码业务角色判断。
- 算力节点重启或断网后，未完成任务必须能在租约过期后自动安全回收重排。

## 3. 备选方案

1. **FastAPI + Celery + Redis**：组件多、常驻内存 > 300 MiB、运维面大。
2. **Go 单二进制 + PostgreSQL 原生事务队列 + 纯函数状态机（选定）**。

## 4. 最终决策

1. **纯函数白名单状态机**：在 `server/internal/statemachine/transitions.go` 中以纯函数转移表显式定义 `TaskStatus`（10 态）与 `MilestoneStatus`（8 态）的全部合法边，以及下游依赖解锁判定 `IsTaskTerminalDone()`（仅 `merged` 与 `succeeded` 视作终态放行）。Store 层每次状态更新前必须通过校验。
2. **PostgreSQL 事务认领 + 心跳租约（Lease）**：
   - `ClaimTask` 使用数据库事务与 `FOR UPDATE SKIP LOCKED` 原子认领队首 `queued` 任务并写入 `runs.lease_until`；
   - 算力节点每 15 秒发送 `POST /api/v1/node/heartbeat` 续期当前 `active_run_id` 的租约；
   - 后台扫描器回收租约过期的失联 Run，并将未达 `max_attempts` 的任务自动重置为 `queued`。
3. **里程碑结项自动清理与阶段推进**：
   - 审批里程碑 DAG 时自动推进 `projects.phase`；
   - 制作人通过 `POST /api/v1/builds/{id}/feedback`（含按需验证产出的 Build）确认结项时，自动将关联活跃里程碑置为 `completed`，并将该里程碑下遗留的 `pending`/`queued` 任务自动转为 `cancelled` 并写入 `task_events` 审计日志。
4. **严格鉴权与零公开运行态**：除 `/healthz` 外全部 `/api/v1/*` 路由强制执行常量时间（`subtle.ConstantTimeCompare`）Operator Bearer 令牌或 SHA-256 哈希 Node 令牌校验；WebGL 试玩包通过限时签名票据 `play_tickets` 由 `play/zipfs.go` 零解压安全分发。

## 5. 影响与权衡

### 正面收益
- 零外部中间件依赖，生产 VPS 上 `smitharness.service` 实测常驻内存仅 **~2.1 MiB**，并发竞争与断电恢复由 PostgreSQL ACID 事务兜底。
- 全部状态流转在 `task_events` 有据可查，配合 `go test -v -race ./...` 可 1 秒验证状态机与并发安全。

### 负面成本与缓解措施
- 长耗时任务依赖心跳续租，若网络短暂抖动可能导致误回收 → 节点心跳周期设为 `15s`、租约窗口远大于心跳周期，并支持按需重试。

## 6. 落地验证与关联代码

- 纯函数状态机：[transitions.go](../../server/internal/statemachine/transitions.go)、[transitions_test.go](../../server/internal/statemachine/transitions_test.go)
- 存储与事务调度：[store.go](../../server/internal/store/store.go)
- HTTP API 与鉴权：[server.go](../../server/internal/httpapi/server.go)、[server_test.go](../../server/internal/httpapi/server_test.go)
