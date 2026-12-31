import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/client';
import type { Build, PlayTicket, Project } from '../api/types';
import { IconPlay } from '../components/Icons';

export function BuildsPlaytestPage({ project }: { project?: Project }) {
  const qc = useQueryClient();
  const [selectedBuildId, setSelectedBuildId] = useState('');
  const [ticket, setTicket] = useState<PlayTicket | null>(null);
  const [rating, setRating] = useState(4);
  const [notes, setNotes] = useState('');
  const [completeMs, setCompleteMs] = useState(false);
  const [downloadErr, setDownloadErr] = useState('');
  const uePlatforms = project?.engine === 'unreal' ? project.target_platforms || [] : [];
  const [verifyPlatform, setVerifyPlatform] = useState(uePlatforms[0] || '');

  const builds = useQuery({
    queryKey: ['builds', project?.id],
    queryFn: () => api.listBuilds(project?.id || ''),
    refetchInterval: 8000,
  });

  const current: Build | undefined =
    builds.data?.find((b) => b.id === selectedBuildId) || builds.data?.[0];

  const playMut = useMutation({
    mutationFn: (buildId: string) => api.issuePlayTicket(buildId),
    onSuccess: (tk) => setTicket(tk),
  });

  const downloadMut = useMutation({
    mutationFn: ({ buildId, idx }: { buildId: string; idx: number }) =>
      api.issueDeliverableDownloadUrl(buildId, idx),
    onSuccess: (res) => {
      setDownloadErr('');
      if (res.url.startsWith('https://') || res.url.startsWith('/api/v1/')) {
        window.open(res.url, '_blank', 'noopener,noreferrer');
      } else {
        setDownloadErr('拒绝打开不安全的下载链接（仅允许 https:// 或站内 /api/v1/ 路径）');
      }
    },
  });

  const verifyMut = useMutation({
    mutationFn: () => api.triggerVerify(project!.id, '', verifyPlatform),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['builds'] });
      qc.invalidateQueries({ queryKey: ['tasks'] });
    },
  });

  const fbMut = useMutation({
    mutationFn: () =>
      api.submitFeedback(current!.id, {
        rating,
        notes,
        complete_milestone: completeMs,
        trigger_reflect: true,
      }),
    onSuccess: () => {
      setNotes('');
      setCompleteMs(false);
      qc.invalidateQueries({ queryKey: ['builds'] });
      qc.invalidateQueries({ queryKey: ['milestones'] });
      qc.invalidateQueries({ queryKey: ['tasks'] });
    },
  });

  return (
    <div className="stack">
      <div className="card">
        <div className="card-head">
          <div>
            <h3>游戏构建与试玩列表</h3>
            <p className="muted">每次里程碑自动导出可试玩构建并产出量化 Scorecard，也可随时对当前 main 触发零额度消耗的确定性构建校验。</p>
          </div>
          <div className="row" style={{ gap: 8 }}>
            {project && uePlatforms.length > 1 && (
              <select
                aria-label="选择校验目标平台"
                style={{ width: 'auto', minWidth: 110 }}
                value={verifyPlatform}
                onChange={(e) => setVerifyPlatform(e.target.value)}
              >
                {uePlatforms.map((pl) => (
                  <option key={pl} value={pl}>
                    {pl}
                  </option>
                ))}
              </select>
            )}
            {project && (
              <button
                className="btn"
                onClick={() => verifyMut.mutate()}
                disabled={verifyMut.isPending}
              >
                {verifyMut.isPending ? '派发中...' : '立即构建与校验'}
              </button>
            )}
            <span className="pill">{builds.data?.length || 0} 个构建</span>
          </div>
        </div>
        {verifyMut.error && (
          <div className="error-banner" style={{ marginBottom: 12 }}>
            {(verifyMut.error as Error).message}
          </div>
        )}
        {playMut.error && (
          <div className="error-banner" style={{ marginBottom: 12 }}>
            {(playMut.error as Error).message}
          </div>
        )}
        {verifyMut.isSuccess && (
          <div className="pill ok" style={{ marginBottom: 12 }}>
            已派发确定性校验任务（零 LLM 消耗），算力节点将自动运行资产/音频/引擎测试与自动化 QA 并生成新构建。
          </div>
        )}
        <table>
          <thead>
            <tr>
              <th>构建 ID</th>
              <th>Git SHA</th>
              <th>评分卡总分</th>
              <th>门禁</th>
              <th>制作人评分</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {builds.data?.map((b) => (
              <tr
                key={b.id}
                className={current?.id === b.id ? 'selected' : ''}
                onClick={() => {
                  setSelectedBuildId(b.id);
                  setTicket(null);
                }}
                style={{ cursor: 'pointer' }}
              >
                <td className="mono">{b.id}</td>
                <td className="mono">{b.git_sha.slice(0, 8)}</td>
                <td className="mono">{b.overall_score.toFixed(1)} / 100</td>
                <td>
                  <span className={`pill ${b.passed ? 'ok' : 'err'}`}>
                    <span className="dot" />
                    {b.passed ? 'PASS' : 'FAIL'}
                  </span>
                </td>
                <td>{b.producer_rating ? `${b.producer_rating} / 5` : '待试玩'}</td>
                <td>
                  <button
                    className="btn primary"
                    style={{ height: 30, padding: '0 12px', fontSize: 12.5 }}
                    disabled={!b.web_artifact_id || playMut.isPending}
                    onClick={(e) => {
                      e.stopPropagation();
                      setSelectedBuildId(b.id);
                      playMut.mutate(b.id);
                    }}
                  >
                    <IconPlay />
                    <span>在线试玩</span>
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {!builds.data?.length && <p className="muted">暂无可试玩的构建。</p>}
      </div>

      {ticket && (
        <div className="card" style={{ borderColor: 'var(--accent-border)' }}>
          <div className="card-head">
            <div>
              <h3>在线试玩（签名有效期 2 小时）</h3>
              <p className="dim mono">{ticket.url}</p>
            </div>
            <div className="row">
              <a className="btn primary" href={ticket.url} target="_blank" rel="noreferrer">
                新标签页全屏试玩
              </a>
              <button className="btn" onClick={() => setTicket(null)}>
                关闭画面
              </button>
            </div>
          </div>
          <iframe
            title="Game Web Playtest"
            src={ticket.url}
            sandbox="allow-scripts allow-pointer-lock allow-downloads"
            style={{ width: '100%', height: 540, border: '1px solid var(--border-strong)', borderRadius: 12, background: '#050507' }}
          />
        </div>
      )}

      {current && (
        <div className="grid-2">
          <div className="card">
            <div className="card-head">
              <h3>构建量化评分卡 · {current.overall_score.toFixed(1)} / 100</h3>
              <span className={`pill ${current.passed ? 'ok' : 'err'}`}>
                <span className="dot" />
                {current.passed ? 'RRC PASS' : 'NEEDS FIX'}
              </span>
            </div>
            <div className="stack" style={{ gap: 12 }}>
              {Object.entries(current.scorecard?.dimensions || {}).map(([key, dim]) => {
                const pct = dim.max > 0 ? Math.min(100, (dim.score / dim.max) * 100) : 0;
                return (
                  <div key={key} className="sub-card" style={{ padding: '10px 14px' }}>
                    <div className="row" style={{ justifyContent: 'space-between' }}>
                      <strong className="mono">{key}</strong>
                      <span className="mono" style={{ color: pct >= 90 ? 'var(--emerald)' : 'var(--accent-soft)' }}>
                        {dim.score} / {dim.max}
                      </span>
                    </div>
                    <div className="score-bar-track">
                      <div className="score-bar-fill" style={{ width: `${pct}%` }} />
                    </div>
                  </div>
                );
              })}
            </div>

            {current.scorecard?.aesthetic_review?.enabled && (
              <div className="sub-card" style={{ marginTop: 14, borderColor: 'var(--accent-border)' }}>
                <div className="row" style={{ justifyContent: 'space-between', marginBottom: 8 }}>
                  <strong>多模态审美评审 · {current.scorecard.aesthetic_review.overall_score.toFixed(1)} / 100</strong>
                  <span className={`pill ${current.scorecard.aesthetic_review.passed ? 'ok' : 'warn'}`}>
                    <span className="dot" />
                    {current.scorecard.aesthetic_review.passed ? 'AESTHETIC PASS' : 'NEEDS POLISH'}
                  </span>
                </div>
                {current.scorecard.aesthetic_review.summary && (
                  <p className="muted" style={{ marginBottom: 10 }}>{current.scorecard.aesthetic_review.summary}</p>
                )}
                {current.scorecard.aesthetic_review.dimensions && (
                  <div className="grid-2" style={{ gap: 8, marginBottom: 10 }}>
                    {Object.entries(current.scorecard.aesthetic_review.dimensions).map(([dk, dv]) => (
                      <div key={dk} style={{ fontSize: 12 }}>
                        <div className="row" style={{ justifyContent: 'space-between' }}>
                          <span className="mono">{dk}</span>
                          <span className="mono">{dv.score}/{dv.max}</span>
                        </div>
                        <div className="score-bar-track">
                          <div className="score-bar-fill" style={{ width: `${dv.max > 0 ? Math.min(100, (dv.score / dv.max) * 100) : 0}%` }} />
                        </div>
                      </div>
                    ))}
                  </div>
                )}
                {current.scorecard.aesthetic_review.defects?.length ? (
                  <div className="stack" style={{ gap: 6 }}>
                    {current.scorecard.aesthetic_review.defects.slice(0, 6).map((d, idx) => (
                      <div key={idx} style={{ fontSize: 12, color: 'var(--muted)' }}>
                        <span className="pill warn" style={{ marginRight: 6 }}>{d.discipline || 'art'}</span>
                        {d.asset ? <span className="mono" style={{ marginRight: 6 }}>{d.asset}</span> : null}
                        <span>{d.issue}</span>
                      </div>
                    ))}
                  </div>
                ) : null}
              </div>
            )}

            {current.deliverables?.length ? (
              <div className="sub-card" style={{ marginTop: 14 }}>
                <div className="dim" style={{ marginBottom: 8 }}>多平台原生安装包交付物（限时预签名直连下载）</div>
                <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                  {current.deliverables.map((d, idx) => (
                    <button
                      key={`${d.platform}-${idx}`}
                      type="button"
                      className="btn primary"
                      disabled={downloadMut.isPending}
                      title={d.sha256 ? `SHA-256: ${d.sha256}` : undefined}
                      onClick={() => downloadMut.mutate({ buildId: current.id, idx })}
                    >
                      下载 {d.label || d.platform.toUpperCase()}
                      {d.size_mb ? ` (${d.size_mb.toFixed(1)} MB)` : ''}
                    </button>
                  ))}
                </div>
                {(downloadMut.error || downloadErr) && (
                  <div className="error-banner" style={{ marginTop: 8 }}>
                    {downloadErr || (downloadMut.error as Error).message}
                  </div>
                )}
              </div>
            ) : null}

            {current.previews?.length ? (
              <div style={{ marginTop: 18 }}>
                <h4 style={{ marginBottom: 10, fontSize: 13.5, color: 'var(--muted)' }}>
                  多模态产物预览（实机录屏 · 运行截图 · 3D 四视角 · 8 帧动作连拍 · 音频频谱与试听）
                </h4>
                <div className="preview-grid">
                  {current.previews.map((pv, i) => (
                    <div key={`${pv.artifact_id}-${i}`} className="preview-card">
                      <div className="row" style={{ justifyContent: 'space-between' }}>
                        <span className="pill">{pv.kind}</span>
                        <span className="mono dim">{pv.label}</span>
                      </div>
                      {pv.kind === 'audio' ? (
                        <audio controls style={{ width: '100%' }} src={api.artifactContentUrl(pv.artifact_id)} />
                      ) : pv.kind === 'qa_video' ? (
                        <video
                          controls
                          playsInline
                          style={{ width: '100%', borderRadius: 8, background: '#050507' }}
                          src={api.artifactContentUrl(pv.artifact_id)}
                        />
                      ) : (
                        <img src={api.artifactContentUrl(pv.artifact_id)} alt={pv.label} />
                      )}
                    </div>
                  ))}
                </div>
              </div>
            ) : null}
          </div>

          <div className="card">
            <div className="card-head">
              <h3>制作人试玩反馈 → 自动触发反思进化</h3>
            </div>
            <form
              className="stack"
              onSubmit={(e) => {
                e.preventDefault();
                fbMut.mutate();
              }}
            >
              <label>
                试玩综合打分（1–5）
                <select value={rating} onChange={(e) => setRating(Number(e.target.value))}>
                  {[5, 4, 3, 2, 1].map((n) => (
                    <option key={n} value={n}>
                      {n} 分
                    </option>
                  ))}
                </select>
              </label>
              <label>
                结构化反馈（手感、视觉质感、音效响度、UI 清晰度、下轮迭代需求）
                <textarea
                  rows={5}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="记录本轮体验亮点与待改进项，提交后 Smitharness 会自动执行 Reflect 提炼经验并更新项目 memory.md..."
                  required
                />
              </label>
              <label className="row" style={{ gridAutoFlow: 'column', justifyContent: 'start' }}>
                <input
                  type="checkbox"
                  checked={completeMs}
                  onChange={(e) => setCompleteMs(e.target.checked)}
                  style={{ width: 'auto' }}
                />
                <span>同时将当前里程碑标记为已完成（Completed）</span>
              </label>
              {fbMut.error && <div className="error-banner">{(fbMut.error as Error).message}</div>}
              {fbMut.isSuccess && <div className="pill ok">反馈已记录并已派发 Reflect 进化任务！</div>}
              <button className="btn primary" type="submit" disabled={fbMut.isPending}>
                {fbMut.isPending ? '提交中...' : '提交试玩反馈并触发 Reflect'}
              </button>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
