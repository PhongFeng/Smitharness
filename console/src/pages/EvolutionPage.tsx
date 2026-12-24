import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/client';
import type { Project } from '../api/types';

export function EvolutionPage({ project }: { project?: Project }) {
  const qc = useQueryClient();

  const lessons = useQuery({
    queryKey: ['lessons', project?.id],
    queryFn: () => api.listLessons(project?.id || ''),
    refetchInterval: 10000,
  });

  const proposals = useQuery({
    queryKey: ['proposals', project?.id],
    queryFn: () => api.listProposals(project?.id || ''),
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
      <div className="card">
        <div className="card-head">
          <h3>双一级 Agent 分学科基准评估（Codex CLI vs Qoder CN CLI）</h3>
          <span className="muted">基于真实运行轨迹自动累计通过率与平均耗时</span>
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
                  <td className="mono">{(row.pass_rate * 100).toFixed(1)}%</td>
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
          <span className="muted">经制作人批准后在下次迭代自动合入游戏仓 .smitharness/skills/</span>
        </div>
        <div className="stack">
          {proposals.data?.map((p) => (
            <div key={p.id} className="card" style={{ background: '#0a111f' }}>
              <div className="card-head">
                <div className="row">
                  <strong className="mono">{p.skill_name}</strong>
                  <span className="pill info mono">
                    v{p.from_version} → v{p.to_version}
                  </span>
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
                        onClick={() => decide.mutate({ id: p.id, status: 'approved' })}
                      >
                        批准升级
                      </button>
                      <button
                        className="btn danger"
                        onClick={() => decide.mutate({ id: p.id, status: 'rejected' })}
                      >
                        拒绝
                      </button>
                    </>
                  )}
                  {p.status === 'approved' && (
                    <button
                      className="btn danger"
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
          {!proposals.data?.length && <p className="muted">暂无待审核的技能优化提案。</p>}
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <h3>项目经验沉淀（.smitharness/lessons.jsonl）</h3>
          <span className="muted">{lessons.data?.length || 0} 条经验</span>
        </div>
        {lessons.data?.length ? (
          <table>
            <thead>
              <tr>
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
                    <span className="pill">{l.discipline}</span> <span className="pill info">{l.agent}</span>
                  </td>
                  <td>{l.symptom}</td>
                  <td>
                    <div className="muted">{l.root_cause}</div>
                    <div>{l.resolution}</div>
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
