import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/client';
import type { AgentID, Discipline, LifecyclePhase, Milestone, PlannedTaskSpec, Project, RunEvent } from '../api/types';

const PHASES: LifecyclePhase[] = ['concept', 'prototype', 'vertical_slice', 'production', 'polish', 'live'];
const DISCIPLINES: Discipline[] = ['product', 'tech', 'blender_3d', 'audio', 'ui', 'godot_dev', 'qa'];

export function MilestoneStudioPage({ project }: { project?: Project }) {
  const qc = useQueryClient();
  const [title, setTitle] = useState('');
  const [phase, setPhase] = useState<LifecyclePhase>('prototype');
  const [goal, setGoal] = useState('');
  const [plannerAgent, setPlannerAgent] = useState<AgentID>('codex');
  const [selectedMsId, setSelectedMsId] = useState('');
  const [editablePlan, setEditablePlan] = useState<PlannedTaskSpec[]>([]);
  const [selectedTaskId, setSelectedTaskId] = useState('');
  const [streamEvents, setStreamEvents] = useState<RunEvent[]>([]);

  const milestones = useQuery({
    queryKey: ['milestones', project?.id],
    queryFn: () => api.listMilestones(project!.id),
    enabled: !!project?.id,
    refetchInterval: 4000,
  });

  const activeMs: Milestone | undefined =
    milestones.data?.find((m) => m.id === selectedMsId) || milestones.data?.[0];

  useEffect(() => {
    if (activeMs?.plan_draft?.tasks) {
      setEditablePlan(activeMs.plan_draft.tasks);
    } else {
      setEditablePlan([]);
    }
  }, [activeMs?.id, activeMs?.status]);

  const tasks = useQuery({
    queryKey: ['tasks', project?.id, activeMs?.id],
    queryFn: () => api.listTasks(project!.id, activeMs?.id || ''),
    enabled: !!project?.id,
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

  useEffect(() => {
    setStreamEvents([]);
    if (!activeRun?.id) return;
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
  }, [activeRun?.id]);

  const createMs = useMutation({
    mutationFn: () =>
      api.createMilestone(project!.id, {
        title,
        phase,
        goal,
        planner_agent: plannerAgent,
      }),
    onSuccess: (res) => {
      setSelectedMsId(res.milestone.id);
      setTitle('');
      setGoal('');
      qc.invalidateQueries({ queryKey: ['milestones', project?.id] });
      qc.invalidateQueries({ queryKey: ['tasks', project?.id] });
    },
  });

  const approveMs = useMutation({
    mutationFn: () => api.approveMilestone(activeMs!.id, editablePlan),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['milestones', project?.id] });
      qc.invalidateQueries({ queryKey: ['tasks', project?.id] });
    },
  });

  const retryTask = useMutation({
    mutationFn: api.retryTask,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['tasks', project?.id] }),
  });

  if (!project) {
    return (
      <div className="card">
        <p className="muted">请先在「游戏项目」页创建或选择一款 3D 游戏。</p>
      </div>
    );
  }

  return (
    <div className="stack">
      <div className="grid-2">
        <div className="card">
          <div className="card-head">
            <h3>发起新里程碑规划 · {project.name}</h3>
            <span className="pill ok">Observe → Plan</span>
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
                  placeholder="M1: 3D 能量晶体收集原型"
                  required
                />
              </label>
              <label>
                游戏研发阶段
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
              规划大脑默认驱动 CLI
              <select value={plannerAgent} onChange={(e) => setPlannerAgent(e.target.value as AgentID)}>
                <option value="codex">OpenAI Codex CLI</option>
                <option value="qoder-cn">Qoder CN CLI</option>
              </select>
            </label>
            <label>
              制作人目标与验收要求（支持描述 3D PBR 模型/动画、音效、UI 与核心玩法）
              <textarea
                rows={4}
                value={goal}
                onChange={(e) => setGoal(e.target.value)}
                placeholder="例如：用 Blender 生成发光能量晶体 3D PBR 模型和悬浮旋转动画；用 Python 代码生成拾取与胜利音效；在 Godot 3D 场景放置 5 颗晶体并接入计数 HUD 与胜利弹窗，导出可在线试玩的 Web 3D 包。"
                required
              />
            </label>
            {createMs.error && <div className="error-banner">{(createMs.error as Error).message}</div>}
            <button className="btn primary" type="submit" disabled={createMs.isPending}>
              {createMs.isPending ? '派发规划中...' : '让 Smitharness 观察仓库并生成里程碑计划'}
            </button>
          </form>
        </div>

        <div className="card">
          <div className="card-head">
            <h3>里程碑列表</h3>
            <span className="muted">{milestones.data?.length || 0} 个里程碑</span>
          </div>
          <div className="stack">
            {milestones.data?.map((m) => (
              <div
                key={m.id}
                className="card"
                style={{
                  padding: 13,
                  cursor: 'pointer',
                  background: '#0a111f',
                  borderColor: activeMs?.id === m.id ? 'var(--mint)' : undefined,
                }}
                onClick={() => setSelectedMsId(m.id)}
              >
                <div className="row" style={{ justifyContent: 'space-between' }}>
                  <strong>{m.title}</strong>
                  <div className="row">
                    <span className="pill info">{m.phase}</span>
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
                </div>
                <p className="muted" style={{ marginTop: 4 }}>
                  {m.goal}
                </p>
              </div>
            ))}
            {!milestones.data?.length && <p className="muted">尚未创建里程碑，请在左侧提出研发目标。</p>}
          </div>
        </div>
      </div>

      {activeMs && activeMs.status === 'awaiting_approval' && (
        <div className="card" style={{ borderColor: 'var(--amber)' }}>
          <div className="card-head">
            <div>
              <h3>审核 Smitharness 里程碑草案 · {activeMs.title}</h3>
              <p className="muted">
                {activeMs.plan_draft?.summary || '可修改任务说明、学科或切换 Codex / Qoder CN 后批准执行（系统会自动追加末尾 Web 3D 导出与 Scorecard 校验任务）。'}
              </p>
            </div>
            <button
              className="btn primary"
              onClick={() => approveMs.mutate()}
              disabled={approveMs.isPending || editablePlan.length === 0}
            >
              {approveMs.isPending ? '派发中...' : `批准并启动执行 (${editablePlan.length} 任务)`}
            </button>
          </div>
          {approveMs.error && <div className="error-banner">{(approveMs.error as Error).message}</div>}
          <div className="stack">
            {editablePlan.map((sp, idx) => (
              <div key={sp.key || idx} className="card" style={{ background: '#0a111f', padding: 14 }}>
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
                      <option value="codex">codex</option>
                      <option value="qoder-cn">qoder-cn</option>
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
            <span className="muted">通过 Harness 门禁后自动合入 main 并推送 GitHub</span>
          </div>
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
                  onClick={() => setSelectedTaskId(t.id)}
                  style={{
                    cursor: 'pointer',
                    background: selectedTask?.id === t.id ? '#121d31' : undefined,
                  }}
                >
                  <td>
                    <strong>{t.title}</strong>
                    <div className="mono muted">
                      {t.kind} {t.merged_sha ? `· merged@${t.merged_sha.slice(0, 8)}` : ''}
                    </div>
                    {t.error_summary && <div style={{ color: 'var(--red)', fontSize: 12 }}>{t.error_summary}</div>}
                  </td>
                  <td>
                    <span className="pill">{t.discipline}</span> <span className="pill info">{t.agent}</span>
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
                      {t.status}
                    </span>
                  </td>
                  <td>
                    {(t.status === 'failed' || t.status === 'blocked' || t.status === 'cancelled') && (
                      <button
                        className="btn"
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

        <div className="card">
          <div className="card-head">
            <div>
              <h3>实时执行轨迹 (SSE Trace)</h3>
              <p className="muted mono">
                {selectedTask ? `${selectedTask.title} · Run ${activeRun?.id || '等待领取'}` : '点击左侧任务查看日志'}
              </p>
            </div>
            {activeRun && <span className="pill info">{activeRun.status}</span>}
          </div>
          <div className="log-box">
            {streamEvents.map((ev) => (
              <div key={ev.id} className={`log-line ${ev.kind}`}>
                [{ev.kind}] {ev.message}
              </div>
            ))}
            {!streamEvents.length && <div className="muted">暂无事件输出...</div>}
          </div>
        </div>
      </div>
    </div>
  );
}
