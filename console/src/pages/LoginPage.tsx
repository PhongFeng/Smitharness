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
    <div className="login-shell">
      <div className="login-card">
        <a className="login-logo" href="/">
          <img src="/favicon.svg" alt="Smitharness" />
          <span className="brand-name">
            Smith<em>arness</em>
          </span>
        </a>
        <div className="stack" style={{ gap: 18 }}>
          <div>
            <h2 style={{ fontFamily: 'var(--display)', fontSize: 22, letterSpacing: '-0.025em' }}>
              登录控制台
            </h2>
            <p className="muted" style={{ marginTop: 6 }}>
              仅限授权制作人与操作员访问。请输入操作员令牌以进入工作台。
            </p>
          </div>
          <form onSubmit={handleLogin} className="stack">
            <label>
              操作员令牌
              <input
                type="password"
                value={tokenInput}
                onChange={(e) => setTokenInput(e.target.value)}
                placeholder="SMITHARNESS_OPERATOR_TOKEN"
                autoFocus
                required
              />
            </label>
            {authError && <div className="error-banner">{authError}</div>}
            <div className="row" style={{ justifyContent: 'space-between', marginTop: 4 }}>
              <a className="btn ghost" href="/">
                返回产品官网
              </a>
              <button className="btn primary" type="submit" disabled={busy}>
                {busy ? '验证中...' : '进入工作台'}
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
}
