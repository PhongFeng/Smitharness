import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/client';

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
          <p>平台共享算力资源池，实时监测节点心跳、游戏引擎、建模工具与已接入的协作 Agent CLI。</p>
        </div>
        <button
          className="btn primary"
          onClick={() => {
            setNewToken('');
            setShowRegister(true);
          }}
        >
          + 注册算力节点
        </button>
      </div>

      <div className="stack">
        {nodes.data?.map((n) => {
          const agentEntries = Object.entries(n.capabilities.agents || {});
          return (
            <div key={n.id} className="card">
              <div className="card-head">
                <div className="row">
                  <strong style={{ fontSize: 17 }}>{n.name}</strong>
                  <span className={`pill ${n.online ? 'ok' : 'err'}`}>{n.online ? '在线' : '离线'}</span>
                  <span className="pill info mono">
                    {n.capabilities.os}/{n.capabilities.arch}
                  </span>
                  {n.capabilities.brain_provider && (
                    <span className="pill mono">Brain: {n.capabilities.brain_provider}</span>
                  )}
                </div>
                <span className="muted mono">
                  最后心跳: {n.last_seen_at ? new Date(n.last_seen_at).toLocaleString() : '从未连接'}
                </span>
              </div>

              <div className="grid-4" style={{ marginBottom: 14 }}>
                <div className="card" style={{ padding: 12, background: '#0a111f' }}>
                  <div className="muted">游戏引擎</div>
                  <div className="mono">{n.capabilities.godot_version || '未探测'}</div>
                </div>
                <div className="card" style={{ padding: 12, background: '#0a111f' }}>
                  <div className="muted">建模与动画</div>
                  <div className="mono">{n.capabilities.blender_version || '未探测'}</div>
                </div>
                <div className="card" style={{ padding: 12, background: '#0a111f' }}>
                  <div className="muted">浏览器自动化 QA</div>
                  <div className="mono">{n.capabilities.chrome_ready ? '就绪' : '未就绪'}</div>
                </div>
                <div className="card" style={{ padding: 12, background: '#0a111f' }}>
                  <div className="muted">Git 远程推送</div>
                  <div className="mono">{n.capabilities.github_ready ? '凭据就绪' : '未配置'}</div>
                </div>
              </div>

              {agentEntries.length > 0 && (
                <div className="grid-2">
                  {agentEntries.map(([aid, st]) => (
                    <div key={aid} className="card" style={{ padding: 14, background: '#0a111f' }}>
                      <div className="row" style={{ justifyContent: 'space-between' }}>
                        <strong className="mono">{aid}</strong>
                        <span className={`pill ${st?.installed ? 'ok' : 'err'}`}>
                          {st?.installed ? st.account || 'installed' : '未安装'}
                        </span>
                      </div>
                      <div className="muted mono" style={{ marginTop: 6 }}>
                        版本: {st?.version || '-'}
                      </div>
                      {st?.quotas?.length ? (
                        <div className="row" style={{ marginTop: 8 }}>
                          {st.quotas.map((q, idx) => (
                            <span key={idx} className="pill info mono">
                              {q.label || `${q.window_minutes || ''}m`}: {q.remaining.toFixed(1)} {q.unit}
                            </span>
                          ))}
                        </div>
                      ) : null}
                    </div>
                  ))}
                </div>
              )}
            </div>
          );
        })}
        {!nodes.data?.length && (
          <div className="card" style={{ textAlign: 'center', padding: 40 }}>
            <p className="muted">尚未注册算力节点，点击右上角「+ 注册算力节点」生成接入令牌。</p>
          </div>
        )}
      </div>

      {showRegister && (
        <div className="modal-backdrop" onClick={() => !regMut.isPending && setShowRegister(false)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="card-head">
              <div>
                <h3>注册新算力节点</h3>
                <p className="muted">为待接入的算力节点签发独立认证令牌。</p>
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
