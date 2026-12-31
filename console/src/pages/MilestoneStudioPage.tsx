import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/client';
import type { AgentID, Discipline, LifecyclePhase, Milestone, PlannedTaskSpec, Project, RunEvent } from '../api/types';
import { IconPlus } from '../components/Icons';

const PHASES: LifecyclePhase[] = ['concept', 'prototype', 'vertical_slice', 'production', 'polish', 'live'];
const DISCIPLINES: Discipline[] = ['product', 'tech', 'blender_3d', 'audio', 'ui', 'engine_dev', 'godot_dev', 'qa'];
const AGENTS: AgentID[] = ['codex', 'qoder-cn', 'antigravity', 'claude-code'];

export function MilestoneStudioPage({ project }: { project: Project }) {
  const qc = useQueryClient();
  const [showNewModal, setShowNewModal] = useState(false);
  const [title, setTitle] = useState('');
  const [phase, setPhase] = useState<LifecyclePhase>('prototype');
  const [goal, setGoal] = useState('');
  const [plannerAgent, setPlannerAgent] = useState<AgentID>('codex');
  const [selectedMsId, setSelectedMsId] = useState('');
  const [editablePlan, setEditablePlan] = useState<PlannedTaskSpec[]>([]);
  const [selectedTaskId, setSelectedTaskId] = useState('');
  const [streamEvents, setStreamEvents] = useState<RunEvent[]>([]);

  const milestones = useQuery({
    queryKey: ['milestones', project.id],
    queryFn: () => api.listMilestones(project.id),
    refetchInterval: 4000,
  });

  const showAllTasks = selectedMsId === '__all__';
  const activeMs: Milestone | undefined = showAllTasks
    ? undefined
    : milestones.data?.find((m) => m.id === selectedMsId) || milestones.data?.[0];

  useEffect(() => {
    if (activeMs?.plan_draft?.tasks) {
      setEditablePlan(activeMs.plan_draft.tasks);
    } else {
      setEditablePlan([]);
    }
  }, [activeMs?.id, activeMs?.status]);

  const tasks = useQuery({
    queryKey: ['tasks', project.id, showAllTasks ? '__all__' : activeMs?.id || ''],
    queryFn: () => api.listTasks(project.id, showAllTasks ? '' : activeMs?.id || ''),
    refetchInterval: 3500,
  });

  const selectedTask = tasks.data?.find((t) => t.id === selectedTaskId) || tasks.data?.[0];

  const runs = useQuery({
    queryKey: ['task-runs', selectedTask?.id],
    queryFn: () => api.listTaskRuns(selectedTask!.id),
    enabled: !!selectedTask?.id,
    refetchInterval: 4000,
  });

  const activeRun = runs.data?.[0];
  const isRunLive = activeRun?.status === 'running';

  const historicalEvents = useQuery({
    queryKey: ['run-events', activeRun?.id],
    queryFn: () => api.listRunEvents(activeRun!.id),
    enabled: !!activeRun?.id && !isRunLive,
  });

  useEffect(() => {
    setStreamEvents([]);
    if (!activeRun?.id || !isRunLive) return;
    const es = new EventSource(api.runStreamUrl(activeRun.id));
    es.addEventListener('run_event', (ev) => {
      try {
        const parsed = JSON.parse((ev as MessageEvent).data) as RunEvent;
        setStreamEvents((prev) => (prev.some((x) => x.id === parsed.id) ? prev : [...prev, parsed]));
      } catch {
        // ignore parse error
      }
    });
    return () => es.close();
  }, [activeRun?.id, isRunLive]);

  const displayedEvents: RunEvent[] = isRunLive ? streamEvents : historicalEvents.data || streamEvents;

  const createMs = useMutation({
    mutationFn: () =>
      api.createMilestone(project.id, {
        title,
        phase,
        goal,
        planner_agent: plannerAgent,
      }),
    onSuccess: (res) => {
      setSelectedMsId(res.milestone.id);
      setShowNewModal(false);
      setTitle('');
      setGoal('');
      qc.invalidateQueries({ queryKey: ['milestones', project.id] });
      qc.invalidateQueries({ queryKey: ['tasks', project.id] });
    },
  });

  const approveMs = useMutation({
    mutationFn: () => api.approveMilestone(activeMs!.id, editablePlan),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['milestones', project.id] });
      qc.invalidateQueries({ queryKey: ['tasks', project.id] });
    },
  });

  const retryTask = useMutation({
    mutationFn: api.retryTask,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['tasks', project.id] }),
  });

  return (
    <div className="stack">
      <div className="card">
        <div className="card-head">
          <div>
            <h3>里程碑规划</h3>
            <p className="muted">按概念、原型、垂直切片、量产与打磨持续推进，每次里程碑自动产出可试玩构建。</p>
          </div>
          <button
            className="btn primary"
            onClick={() => {
              createMs.reset();
              setShowNewModal(true);
            }}
          >
            <IconPlus />
            <span>发起新里程碑</span>
          </button>
        </div>

        {milestones.data?.length ? (
          <div className="row" style={{ gap: 10 }}>
            {milestones.data.map((m) => (
              <div
                key={m.id}
                className="sub-card"
                style={{
                  cursor: 'pointer',
                  borderColor: activeMs?.id === m.id ? 'var(--accent-border)' : undefined,
                  background: activeMs?.id === m.id ? 'var(--accent-bg)' : undefined,
                  minWidth: 240,
                  flex: '1 1 250px',
                }}
                onClick={() => setSelectedMsId(m.id)}
              >
                <div className="row" style={{ justifyContent: 'space-between' }}>
                  <strong>{m.title}</strong>
                  <span
                    className={`pill ${
                      m.status === 'completed' || m.status === 'ready_for_review'
                        ? 'ok'
                        : m.status === 'awaiting_approval'
                          ? 'warn'
                          : 'info'
                    }`}
                  >
                    {m.status}
                  </span>
                </div>
                <p className="dim" style={{ marginTop: 6 }}>
                  {m.phase} · {m.goal.slice(0, 76)}
                  {m.goal.length > 76 ? '...' : ''}
                </p>
              </div>
            ))}
          </div>
        ) : (
          <p className="muted">本项目尚未创建里程碑，点击右上角「发起新里程碑」开始第一次迭代规划。</p>
        )}
      </div>

      {activeMs && activeMs.status === 'awaiting_approval' && (
        <div className="card" style={{ borderColor: 'var(--accent-border)' }}>
          <div className="card-head">
            <div>
              <h3>审核里程碑草案 · {activeMs.title}</h3>
              <p className="muted">
                {activeMs.plan_draft?.summary || '可修改任务说明、学科或切换执行 Agent 后批准执行（系统会自动追加末尾构建导出与 Scorecard 校验任务）。'}
              </p>
            </div>
            <div className="row" style={{ gap: 8 }}>
              <button
                type="button"
                className="btn"
                onClick={() =>
                  setEditablePlan((prev) => {
                    let seq = prev.length + 1;
                    while (prev.some((item) => item.key === `task-${seq}`)) {
                      seq += 1;
                    }
                    return [
                      ...prev,
                      {
                        key: `task-${seq}`,
                        title: '新增任务',
                        kind: 'execute',
                        discipline: 'engine_dev',
                        agent: activeMs.planner_agent || 'codex',
                        instructions: '',
                        acceptance_criteria: [],
                        depends_on: [],
                      },
                    ];
                  })
                }
              >
                <IconPlus />
                <span>添加任务</span>
              </button>
              <button
                className="btn primary"
                onClick={() => approveMs.mutate()}
                disabled={approveMs.isPending || editablePlan.length === 0}
              >
                {approveMs.isPending ? '派发中...' : `批准并启动执行 (${editablePlan.length} 任务)`}
              </button>
            </div>
          </div>
          {approveMs.error && <div className="error-banner">{(approveMs.error as Error).message}</div>}
          <div className="stack">
            {editablePlan.map((sp, idx) => (
              <div key={sp.key || idx} className="sub-card">
                <div className="row" style={{ justifyContent: 'space-between', marginBottom: 8 }}>
                  <span className="mono dim">
                    #{idx + 1} · {sp.key || `step-${idx + 1}`}
                  </span>
                  <button
                    type="button"
                    className="btn ghost"
                    style={{ height: 26, padding: '0 8px', fontSize: 12, color: 'var(--rose)' }}
                    onClick={() =>
                      setEditablePlan((prev) => {
                        const removedKey = prev[idx]?.key;
                        return prev
                          .filter((_, i) => i !== idx)
                          .map((item) => ({
                            ...item,
                            depends_on: removedKey
                              ? (item.depends_on || []).filter((dep) => dep !== removedKey)
                              : item.depends_on || [],
                          }));
                      })
                    }
                    disabled={editablePlan.length <= 1}
                  >
                    移除
                  </button>
                </div>
                <div className="grid-3">
                  <label>
                    任务标题
                    <input
                      value={sp.title}
                      onChange={(e) => {
                        const next = [...editablePlan];
                        next[idx] = { ...sp, title: e.target.value };
                        setEditablePlan(next);
                      }}
                    />
                  </label>
                  <label>
                    学科
                    <select
                      value={sp.discipline}
                      onChange={(e) => {
                        const next = [...editablePlan];
                        next[idx] = { ...sp, discipline: e.target.value as Discipline };
                        setEditablePlan(next);
                      }}
                    >
                      {DISCIPLINES.map((d) => (
                        <option key={d} value={d}>
                          {d}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    执行 Agent
                    <select
                      value={sp.agent}
                      onChange={(e) => {
                        const next = [...editablePlan];
                        next[idx] = { ...sp, agent: e.target.value as AgentID };
                        setEditablePlan(next);
                      }}
                    >
                      {AGENTS.map((a) => (
                        <option key={a} value={a}>
                          {a}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <label style={{ marginTop: 10 }}>
                  任务指令
                  <textarea
                    rows={2}
                    value={sp.instructions}
                    onChange={(e) => {
                      const next = [...editablePlan];
                      next[idx] = { ...sp, instructions: e.target.value };
                      setEditablePlan(next);
                    }}
                  />
                </label>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="grid-2">
        <div className="card">
          <div className="card-head">
            <h3>任务队列与合并状态</h3>
            <div className="row" style={{ gap: 8 }}>
              {milestones.data && milestones.data.length > 0 && (
                <button
                  type="button"
                  className={`pill ${showAllTasks ? 'info' : ''}`}
                  style={{ cursor: 'pointer' }}
                  onClick={() => setSelectedMsId(showAllTasks ? milestones.data?.[0]?.id || '' : '__all__')}
                >
                  {showAllTasks ? '当前: 全部项目任务' : '查看全部任务（含初始化/校验）'}
                </button>
              )}
              <span className="dim">通过门禁后自动合入 main</span>
            </div>
          </div>
          {retryTask.error && (
            <div className="error-banner" style={{ marginBottom: 12 }}>
              {(retryTask.error as Error).message}
            </div>
          )}
          <table>
            <thead>
              <tr>
                <th>任务</th>
                <th>学科 / Agent</th>
                <th>状态</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {tasks.data?.map((t) => (
                <tr
                  key={t.id}
                  className={selectedTask?.id === t.id ? 'selected' : ''}
                  onClick={() => setSelectedTaskId(t.id)}
                  style={{ cursor: 'pointer' }}
                >
                  <td>
                    <strong>{t.title}</strong>
                    <div className="mono dim">
                      {t.kind} {t.merged_sha ? `· merged@${t.merged_sha.slice(0, 7)}` : ''}
                    </div>
                    {t.error_summary && <div style={{ color: 'var(--rose)', fontSize: 12, marginTop: 3 }}>{t.error_summary}</div>}
                  </td>
                  <td>
                    <div className="row" style={{ gap: 5 }}>
                      <span className="pill">{t.discipline}</span>
                      <span className="pill info">{t.agent}</span>
                    </div>
                  </td>
                  <td>
                    <span
                      className={`pill ${
                        t.status === 'merged' || t.status === 'succeeded'
                          ? 'ok'
                          : t.status === 'failed' || t.status === 'blocked'
                            ? 'err'
                            : 'warn'
                      }`}
                    >
                      <span className="dot" />
                      {t.status}
                    </span>
                  </td>
                  <td>
                    {(t.status === 'failed' || t.status === 'blocked' || t.status === 'cancelled') && (
                      <button
                        className="btn"
                        style={{ height: 28, padding: '0 10px', fontSize: 12 }}
                        disabled={retryTask.isPending}
                        onClick={(e) => {
                          e.stopPropagation();
                          retryTask.mutate(t.id);
                        }}
                      >
                        重试
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!tasks.data?.length && <p className="muted">暂无任务记录。</p>}
        </div>

        <div className="card" style={{ padding: 0, overflow: 'hidden', display: 'flex', flexDirection: 'column' }}>
          <div className="terminal" style={{ border: 'none', borderRadius: 0, flex: 1 }}>
            <div className="terminal-bar">
              <span>{selectedTask ? `${selectedTask.title} · ${activeRun?.id || 'pending'}` : 'SSE TRACE STREAM'}</span>
              {activeRun && (
                <span className={`pill ${activeRun.status === 'succeeded' ? 'ok' : activeRun.status === 'failed' ? 'err' : 'warn'}`} style={{ padding: '1px 7px', fontSize: 10.5 }}>
                  {activeRun.status}
                </span>
              )}
            </div>
            <div className="log-box">
              {displayedEvents.map((ev) => (
                <div key={ev.id} className={`log-line ${ev.kind}`}>
                  <span className="log-tag">{ev.kind}</span>
                  <span className="log-msg">{ev.message}</span>
                </div>
              ))}
              {!displayedEvents.length && <div className="dim">选择左侧任务查看实时 Agent 轨迹与工具调用日志...</div>}
            </div>
          </div>
        </div>
      </div>

      {showNewModal && (
        <div className="modal-backdrop" onClick={() => !createMs.isPending && setShowNewModal(false)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="card-head">
              <div>
                <h3>发起新里程碑 · {project.name}</h3>
                <p className="muted" style={{ marginTop: 3 }}>
                  提交目标后，Smitharness 会先观察当前仓库与记忆，生成待审批的任务草案。
                </p>
              </div>
              <button className="btn ghost" onClick={() => setShowNewModal(false)} disabled={createMs.isPending}>
                ✕
              </button>
            </div>

            <form
              className="stack"
              onSubmit={(e) => {
                e.preventDefault();
                createMs.mutate();
              }}
            >
              <div className="grid-2">
                <label>
                  里程碑名称
                  <input
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    placeholder="M1: 核心玩法原型"
                    autoFocus
                    required
                  />
                </label>
                <label>
                  研发阶段
                  <select value={phase} onChange={(e) => setPhase(e.target.value as LifecyclePhase)}>
                    {PHASES.map((p) => (
                      <option key={p} value={p}>
                        {p}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <label>
                规划驱动 Agent CLI
                <select value={plannerAgent} onChange={(e) => setPlannerAgent(e.target.value as AgentID)}>
                  {AGENTS.map((a) => (
                    <option key={a} value={a}>
                      {a}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                制作人目标与验收要求
                <textarea
                  rows={5}
                  value={goal}
                  onChange={(e) => setGoal(e.target.value)}
                  placeholder="描述本里程碑的玩法机制、美术模型/动画、音效、UI 与可玩性验收标准..."
                  required
                />
              </label>
              {createMs.error && <div className="error-banner">{(createMs.error as Error).message}</div>}
              <div className="row" style={{ justifyContent: 'flex-end' }}>
                <button type="button" className="btn" onClick={() => setShowNewModal(false)} disabled={createMs.isPending}>
                  取消
                </button>
                <button className="btn primary" type="submit" disabled={createMs.isPending}>
                  {createMs.isPending ? '派发规划中...' : '生成里程碑草案'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
