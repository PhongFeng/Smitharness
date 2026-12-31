import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/client';
import { IconPlus } from '../components/Icons';

export function NodePage() {
  const qc = useQueryClient();
  const [showRegister, setShowRegister] = useState(false);
  const [name, setName] = useState('');
  const [newToken, setNewToken] = useState('');

  const nodes = useQuery({
    queryKey: ['nodes'],
    queryFn: api.listNodes,
    refetchInterval: 8000,
  });

  const regMut = useMutation({
    mutationFn: api.registerNode,
    onSuccess: (res) => {
      setNewToken(res.token);
      setName('');
      qc.invalidateQueries({ queryKey: ['nodes'] });
    },
  });

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1>算力节点</h1>
          <p>平台共享算力资源池，实时监测节点心跳、引擎工具链与已接入的协作 Agent CLI。</p>
        </div>
        <button
          className="btn primary"
          onClick={() => {
            regMut.reset();
            setNewToken('');
            setShowRegister(true);
          }}
        >
          <IconPlus />
          <span>注册算力节点</span>
        </button>
      </div>

      <div className="stack">
        {nodes.data?.map((n) => {
          const agentEntries = Object.entries(n.capabilities.agents || {});
          return (
            <div key={n.id} className="card">
              <div className="card-head">
                <div className="row">
                  <strong style={{ fontFamily: 'var(--display)', fontSize: 18 }}>{n.name}</strong>
                  <span className={`pill ${n.online ? 'ok' : 'err'}`}>
                    <span className="dot" />
                    {n.online ? '在线' : '离线'}
                  </span>
                  {(n.capabilities.os || n.capabilities.arch) && (
                    <span className="pill info mono">
                      {[n.capabilities.os, n.capabilities.arch].filter(Boolean).join('/')}
                    </span>
                  )}
                  {n.capabilities.brain_provider && (
                    <span className="pill mono">Brain: {n.capabilities.brain_provider}</span>
                  )}
                </div>
                <span className="dim mono">
                  最后心跳: {n.last_seen_at ? new Date(n.last_seen_at).toLocaleString() : '从未连接'}
                </span>
              </div>

              <div className="grid-4" style={{ marginBottom: 14 }}>
                <div className="sub-card">
                  <div className="dim">已就绪游戏引擎</div>
                  <div className="row" style={{ marginTop: 6, gap: 6, flexWrap: 'wrap' }}>
                    {n.capabilities.engines && Object.keys(n.capabilities.engines).length > 0 ? (
                      Object.entries(n.capabilities.engines).map(([eid, cap]) => (
                        <span key={eid} className={`pill mono ${cap.available ? 'ok' : ''}`}>
                          <span className="dot" />
                          {eid}
                          {cap.version ? ` ${cap.version.slice(0, 12)}` : ''}
                          {cap.available && cap.platforms?.length ? ` (${cap.platforms.join('/')})` : ''}
                          {cap.mcp_ready ? ' · MCP' : ''}
                        </span>
                      ))
                    ) : (
                      <span className="mono">{n.capabilities.godot_version || '未探测'}</span>
                    )}
                  </div>
                </div>
                <div className="sub-card">
                  <div className="dim">建模与动画</div>
                  <div className="mono" style={{ marginTop: 4 }}>{n.capabilities.blender_version || '未探测'}</div>
                </div>
                <div className="sub-card">
                  <div className="dim">浏览器自动化 QA</div>
                  <div className="mono" style={{ marginTop: 4, color: n.capabilities.chrome_ready ? 'var(--emerald)' : 'var(--dim)' }}>
                    {n.capabilities.chrome_ready ? '就绪' : '未就绪'}
                  </div>
                </div>
                <div className="sub-card">
                  <div className="dim">Git 远程推送</div>
                  <div className="mono" style={{ marginTop: 4, color: n.capabilities.github_ready ? 'var(--emerald)' : 'var(--dim)' }}>
                    {n.capabilities.github_ready ? '凭据就绪' : '未配置'}
                  </div>
                </div>
              </div>

              {n.capabilities.media_engines && Object.keys(n.capabilities.media_engines).length > 0 && (
                <div className="sub-card" style={{ marginBottom: 14 }}>
                  <div className="dim" style={{ marginBottom: 8 }}>本地多模态资产引擎（Apple Silicon 隔离环境）</div>
                  <div className="row" style={{ gap: 8 }}>
                    {Object.entries(n.capabilities.media_engines).map(([eng, ok]) => (
                      <span key={eng} className={`pill mono ${ok ? 'ok' : ''}`}>
                        <span className="dot" />
                        {eng}
                      </span>
                    ))}
                  </div>
                </div>
              )}

              {agentEntries.length > 0 && (
                <div className="grid-2">
                  {agentEntries.map(([aid, st]) => (
                    <div key={aid} className="sub-card">
                      <div className="row" style={{ justifyContent: 'space-between' }}>
                        <strong className="mono" style={{ fontSize: 13.5 }}>{aid}</strong>
                        <span
                          className={`pill ${
                            !st?.installed
                              ? 'err'
                              : st.account === 'auth_required' || st.account === 'limited'
                                ? 'warn'
                                : 'ok'
                          }`}
                        >
                          <span className="dot" />
                          {st?.installed ? st.account || 'installed' : '未安装'}
                        </span>
                      </div>
                      <div className="dim mono" style={{ marginTop: 6 }}>
                        版本: {st?.version || '-'}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          );
        })}
        {!nodes.data?.length && (
          <div className="card" style={{ textAlign: 'center', padding: 48 }}>
            <p className="muted">尚未注册算力节点，点击右上角「注册算力节点」生成接入令牌。</p>
          </div>
        )}
      </div>

      {showRegister && (
        <div className="modal-backdrop" onClick={() => !regMut.isPending && setShowRegister(false)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="card-head">
              <div>
                <h3>注册新算力节点</h3>
                <p className="muted" style={{ marginTop: 3 }}>
                  为待接入的算力节点签发独立认证令牌。
                </p>
              </div>
              <button className="btn ghost" onClick={() => setShowRegister(false)} disabled={regMut.isPending}>
                ✕
              </button>
            </div>

            <form
              className="stack"
              onSubmit={(e) => {
                e.preventDefault();
                regMut.mutate(name);
              }}
            >
              <label>
                节点名称
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="输入节点名称（例如 compute-node-01）"
                  autoFocus
                  required
                />
              </label>
              {regMut.error && <div className="error-banner">{(regMut.error as Error).message}</div>}
              {newToken && (
                <div className="stack" style={{ gap: 6 }}>
                  <div className="muted">请立即保存到节点 `~/.smitharness/node.token`（权限 0600，仅展示一次）：</div>
                  <pre className="pre-doc mono">{newToken}</pre>
                </div>
              )}
              <div className="row" style={{ justifyContent: 'flex-end' }}>
                <button type="button" className="btn" onClick={() => setShowRegister(false)}>
                  关闭
                </button>
                <button className="btn primary" type="submit" disabled={regMut.isPending}>
                  {regMut.isPending ? '生成中...' : '生成节点令牌'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
