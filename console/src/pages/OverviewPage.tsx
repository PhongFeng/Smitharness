import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api, setStoredToken } from '../api/client';

export function OverviewPage({
  authenticated,
  onSignedIn,
}: {
  authenticated: boolean;
  onSignedIn: () => void;
}) {
  const [tokenInput, setTokenInput] = useState('');
  const [authError, setAuthError] = useState('');
  const [busy, setBusy] = useState(false);

  const overview = useQuery({
    queryKey: ['public-overview'],
    queryFn: api.publicOverview,
    refetchInterval: 15000,
  });

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    setAuthError('');
    setBusy(true);
    try {
      await api.checkAuth(tokenInput);
      setStoredToken(tokenInput);
      onSignedIn();
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : '认证失败');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <div className="grid-3">
        <div className="card">
          <div className="muted">在线算力节点</div>
          <div className="stat-num">
            {overview.data ? `${overview.data.online_nodes} / ${overview.data.total_nodes}` : '-'}
          </div>
          <div className="muted">最近 45 秒心跳在线</div>
        </div>
        <div className="card">
          <div className="muted">3D 游戏项目</div>
          <div className="stat-num">{overview.data?.project_count ?? '-'}</div>
          <div className="muted">独立 Git 仓库持续迭代</div>
        </div>
        <div className="card">
          <div className="muted">一级协作 Agent</div>
          <div className="stat-num">2</div>
          <div className="muted">Codex CLI · Qoder CN CLI</div>
        </div>
      </div>

      {!authenticated && (
        <div className="card">
          <div className="card-head">
            <div>
              <h3>制作人 / 操作员登录</h3>
              <p className="muted">输入服务器操作员令牌以远程操控算力节点上的 Smitharness Agent。</p>
            </div>
          </div>
          <form onSubmit={handleLogin} className="stack" style={{ maxWidth: 520 }}>
            <label>
              操作员令牌（SMITHARNESS_OPERATOR_TOKEN）
              <input
                type="password"
                value={tokenInput}
                onChange={(e) => setTokenInput(e.target.value)}
                placeholder="输入操作员 Bearer Token"
                required
              />
            </label>
            {authError && <div className="error-banner">{authError}</div>}
            <div className="row">
              <button className="btn primary" type="submit" disabled={busy}>
                {busy ? '验证中...' : '登录控制台'}
              </button>
              <a className="btn" href="/">
                返回产品官网
              </a>
            </div>
          </form>
        </div>
      )}

      <div className="card">
        <div className="card-head">
          <h3>近期 Godot 3D Web 构建</h3>
          <span className="muted">仅展示公开项目名、阶段与评分卡总分</span>
        </div>
        {overview.data?.recent_builds?.length ? (
          <table>
            <thead>
              <tr>
                <th>游戏项目</th>
                <th>生命周期阶段</th>
                <th>评分卡</th>
                <th>门禁状态</th>
                <th>时间</th>
              </tr>
            </thead>
            <tbody>
              {overview.data.recent_builds.map((b) => (
                <tr key={b.build_id}>
                  <td>
                    <strong>{b.project_name}</strong> <span className="muted mono">({b.project_slug})</span>
                  </td>
                  <td>
                    <span className="pill info">{b.phase}</span>
                  </td>
                  <td className="mono">{b.overall_score.toFixed(1)} / 100</td>
                  <td>
                    <span className={`pill ${b.passed ? 'ok' : 'err'}`}>{b.passed ? 'PASS' : 'FAIL'}</span>
                  </td>
                  <td className="muted">{new Date(b.created_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="muted">尚无已验证的 3D 构建记录。</p>
        )}
      </div>
    </div>
  );
}
