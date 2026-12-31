import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/client';
import type { Project } from '../api/types';

export function EvolutionPage({
  projects,
  onOpenProjectMemory,
}: {
  projects: Project[];
  onOpenProjectMemory: (projectId: string) => void;
}) {
  const qc = useQueryClient();
  const [filterProjectId, setFilterProjectId] = useState('');

  const projectNameById = new Map(projects.map((p) => [p.id, p.name]));

  const lessons = useQuery({
    queryKey: ['lessons', filterProjectId],
    queryFn: () => api.listLessons(filterProjectId),
    refetchInterval: 10000,
  });

  const proposals = useQuery({
    queryKey: ['proposals', filterProjectId],
    queryFn: () => api.listProposals(filterProjectId),
    refetchInterval: 10000,
  });

  const benchmarks = useQuery({
    queryKey: ['benchmarks'],
    queryFn: api.benchmarks,
    refetchInterval: 15000,
  });

  const decide = useMutation({
    mutationFn: ({ id, status }: { id: string; status: 'approved' | 'rejected' | 'rolled_back' }) =>
      api.decideProposal(id, status),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['proposals'] }),
  });

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1>进化与评测</h1>
          <p>跨全部游戏项目汇总协作 Agent 分学科基准、技能优化提案与经验知识库。</p>
        </div>
        <div className="row">
          <label style={{ gridAutoFlow: 'column', alignItems: 'center', gap: 8 }}>
            <span>按游戏筛选：</span>
            <select
              style={{ width: 'auto', minWidth: 190 }}
              value={filterProjectId}
              onChange={(e) => setFilterProjectId(e.target.value)}
            >
              <option value="">全部游戏（全平台）</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <h3>协作 Agent 分学科基准评估（全平台汇总）</h3>
          <span className="dim">基于真实运行轨迹累计通过率与平均耗时</span>
        </div>
        {benchmarks.data?.length ? (
          <table>
            <thead>
              <tr>
                <th>游戏学科</th>
                <th>执行 Agent</th>
                <th>总运行次数</th>
                <th>成功次数</th>
                <th>通过率</th>
                <th>平均耗时</th>
              </tr>
            </thead>
            <tbody>
              {benchmarks.data.map((row) => (
                <tr key={`${row.discipline}-${row.agent}`}>
                  <td className="mono">{row.discipline}</td>
                  <td>
                    <span className="pill info">{row.agent}</span>
                  </td>
                  <td className="mono">{row.total_runs}</td>
                  <td className="mono">{row.succeeded_runs}</td>
                  <td className="mono" style={{ color: row.pass_rate >= 0.8 ? 'var(--emerald)' : 'var(--accent-soft)' }}>
                    {(row.pass_rate * 100).toFixed(1)}%
                  </td>
                  <td className="mono">{(row.avg_duration_ms / 1000).toFixed(1)}s</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="muted">尚无已完成的执行数据，运行任务后将自动汇总基准。</p>
        )}
      </div>

      <div className="card">
        <div className="card-head">
          <h3>技能优化提案与版本回滚（SKILL.md Evolution）</h3>
          <span className="pill">{proposals.data?.length || 0} 条提案</span>
        </div>
        {decide.error && (
          <div className="error-banner" style={{ marginBottom: 12 }}>
            {(decide.error as Error).message}
          </div>
        )}
        <div className="stack">
          {proposals.data?.map((p) => (
            <div key={p.id} className="sub-card">
              <div className="card-head" style={{ marginBottom: 10 }}>
                <div className="row">
                  <strong className="mono">{p.skill_name}</strong>
                  <span className="pill info mono">
                    v{p.from_version} → v{p.to_version}
                  </span>
                  {p.project_id && (
                    <button
                      className="pill"
                      style={{ cursor: 'pointer' }}
                      onClick={() => onOpenProjectMemory(p.project_id!)}
                    >
                      来源: {projectNameById.get(p.project_id) || p.project_id}
                    </button>
                  )}
                  <span
                    className={`pill ${
                      p.status === 'approved' ? 'ok' : p.status === 'pending' ? 'warn' : 'err'
                    }`}
                  >
                    {p.status}
                  </span>
                </div>
                <div className="row">
                  {p.status === 'pending' && (
                    <>
                      <button
                        className="btn primary"
                        disabled={decide.isPending}
                        onClick={() => decide.mutate({ id: p.id, status: 'approved' })}
                      >
                        批准升级
                      </button>
                      <button
                        className="btn danger"
                        disabled={decide.isPending}
                        onClick={() => decide.mutate({ id: p.id, status: 'rejected' })}
                      >
                        拒绝
                      </button>
                    </>
                  )}
                  {p.status === 'approved' && (
                    <button
                      className="btn danger"
                      disabled={decide.isPending}
                      onClick={() => decide.mutate({ id: p.id, status: 'rolled_back' })}
                    >
                      一键回滚至 v{p.from_version}
                    </button>
                  )}
                </div>
              </div>
              <p className="muted">{p.rationale}</p>
              <pre className="pre-doc mono" style={{ marginTop: 10 }}>
                {p.diff_patch}
              </pre>
            </div>
          ))}
          {!proposals.data?.length && <p className="muted">暂无技能优化提案。</p>}
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <h3>跨项目经验库（lessons.jsonl）</h3>
          <span className="pill">{lessons.data?.length || 0} 条</span>
        </div>
        {lessons.data?.length ? (
          <table>
            <thead>
              <tr>
                <th>所属游戏</th>
                <th>学科 / Agent</th>
                <th>现象</th>
                <th>根因与解法</th>
                <th>防回归规则</th>
              </tr>
            </thead>
            <tbody>
              {lessons.data.map((l) => (
                <tr key={l.id}>
                  <td>
                    <button
                      className="btn ghost"
                      style={{ height: 26, padding: '0 8px', fontSize: 12.5 }}
                      onClick={() => onOpenProjectMemory(l.project_id)}
                    >
                      {projectNameById.get(l.project_id) || l.project_id}
                    </button>
                  </td>
                  <td>
                    <div className="row" style={{ gap: 5 }}>
                      <span className="pill">{l.discipline}</span>
                      <span className="pill info">{l.agent}</span>
                    </div>
                  </td>
                  <td>{l.symptom}</td>
                  <td>
                    <div className="dim">{l.root_cause}</div>
                    <div style={{ marginTop: 2 }}>{l.resolution}</div>
                  </td>
                  <td className="mono">{l.check_rule || '-'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="muted">完成试玩反馈与 Reflect 后，经验记录会在此累积。</p>
        )}
      </div>
    </div>
  );
}
