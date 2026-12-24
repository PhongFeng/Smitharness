import { useState } from 'react';
import { api, setStoredToken } from '../api/client';

export function LoginPage({ onSignedIn }: { onSignedIn: () => void }) {
  const [tokenInput, setTokenInput] = useState('');
  const [authError, setAuthError] = useState('');
  const [busy, setBusy] = useState(false);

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
    <div className="login-wrap">
      <div className="login-card">
        <div className="stack" style={{ gap: 18 }}>
          <div>
            <div className="login-brand">
              <img src="/favicon.svg" alt="Smitharness" width={28} height={28} />
              <span className="login-eyebrow">Studio Control Plane</span>
            </div>
            <h2>登录制作人工作台</h2>
            <p className="muted" style={{ marginTop: 6 }}>
              输入操作员令牌以管理游戏项目、算力节点与构建任务。
            </p>
          </div>
          <form onSubmit={handleLogin} className="stack">
            <label>
              操作员令牌
              <input
                type="password"
                value={tokenInput}
                onChange={(e) => setTokenInput(e.target.value)}
                placeholder="输入 SMITHARNESS_OPERATOR_TOKEN"
                autoFocus
                required
              />
            </label>
            {authError && <div className="error-banner">{authError}</div>}
            <div className="row" style={{ justifyContent: 'space-between', marginTop: 4 }}>
              <button className="btn primary" type="submit" disabled={busy}>
                {busy ? '验证中...' : '登录工作台'}
              </button>
              <a className="btn ghost" href="https://smitharness.agentrib.com/">
                ← 返回官网
              </a>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
}
