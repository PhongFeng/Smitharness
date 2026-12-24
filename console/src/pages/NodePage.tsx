import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/client';

export function NodePage() {
  const qc = useQueryClient();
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
      <div className="card">
        <div className="card-head">
          <h3>算力节点与工具链状态</h3>
          <span className="muted">实时心跳上报游戏引擎、建模工具与已接入的协作 Agent CLI 状态</span>
        </div>
        <div className="stack">
          {nodes.data?.map((n) => {
            const agentEntries = Object.entries(n.capabilities.agents || {});
            return (
              <div key={n.id} className="card" style={{ background: '#0a111f' }}>
                <div className="card-head">
                  <div className="row">
                    <strong>{n.name}</strong>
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
                  <div className="card" style={{ padding: 12 }}>
                    <div className="muted">游戏引擎</div>
                    <div className="mono">{n.capabilities.godot_version || '未探测'}</div>
                  </div>
                  <div className="card" style={{ padding: 12 }}>
                    <div className="muted">建模与动画</div>
                    <div className="mono">{n.capabilities.blender_version || '未探测'}</div>
                  </div>
                  <div className="card" style={{ padding: 12 }}>
                    <div className="muted">浏览器自动化 QA</div>
                    <div className="mono">{n.capabilities.chrome_ready ? '就绪' : '未就绪'}</div>
                  </div>
                  <div className="card" style={{ padding: 12 }}>
                    <div className="muted">Git 远程推送</div>
                    <div className="mono">{n.capabilities.github_ready ? '凭据就绪' : '未配置'}</div>
                  </div>
                </div>

                {agentEntries.length > 0 && (
                  <div className="grid-2">
                    {agentEntries.map(([aid, st]) => (
                      <div key={aid} className="card" style={{ padding: 14 }}>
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
          {!nodes.data?.length && <p className="muted">尚未注册算力节点。</p>}
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <h3>注册新算力节点</h3>
        </div>
        <form
          className="row"
          onSubmit={(e) => {
            e.preventDefault();
            regMut.mutate(name);
          }}
        >
          <input
            style={{ maxWidth: 340 }}
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="输入节点名称（例如 compute-node-01）"
            required
          />
          <button className="btn primary" type="submit" disabled={regMut.isPending}>
            生成节点令牌
          </button>
        </form>
        {regMut.error && (
          <div className="error-banner" style={{ marginTop: 10 }}>
            {(regMut.error as Error).message}
          </div>
        )}
        {newToken && (
          <div style={{ marginTop: 12 }}>
            <div className="muted">请立即保存到算力节点 `~/.smitharness/node.token`（权限 0600，仅展示一次）：</div>
            <pre className="pre-doc mono" style={{ marginTop: 6 }}>
              {newToken}
            </pre>
          </div>
        )}
      </div>
    </div>
  );
}
