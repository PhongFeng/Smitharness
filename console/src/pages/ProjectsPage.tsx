import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/client';
import type { Project } from '../api/types';

export function ProjectsPage({
  selectedProjectId,
  onSelectProject,
}: {
  selectedProjectId: string;
  onSelectProject: (p: Project) => void;
}) {
  const qc = useQueryClient();
  const [slug, setSlug] = useState('');
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [repoUrl, setRepoUrl] = useState('');
  const [autoCreate, setAutoCreate] = useState(true);
  const [selectedDoc, setSelectedDoc] = useState('docs/product/gdd.md');

  const projects = useQuery({
    queryKey: ['projects'],
    queryFn: api.listProjects,
    refetchInterval: 8000,
  });

  const createMut = useMutation({
    mutationFn: api.createProject,
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ['projects'] });
      onSelectProject(res.project);
      setSlug('');
      setName('');
      setDescription('');
      setRepoUrl('');
    },
  });

  const current = projects.data?.find((p) => p.id === selectedProjectId) || projects.data?.[0];
  const docsMap = current?.docs_snapshot || {};
  const docKeys = Object.keys(docsMap);

  return (
    <div className="stack">
      <div className="grid-2">
        <div className="card">
          <div className="card-head">
            <h3>新建 3D 游戏项目</h3>
            <span className="pill ok">Godot 4 3D Web 模板</span>
          </div>
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              createMut.mutate({
                slug,
                name,
                description,
                repo_url: repoUrl,
                auto_create_repo: autoCreate,
              });
            }}
          >
            <div className="grid-2">
              <label>
                项目标识 (slug)
                <input
                  value={slug}
                  onChange={(e) => setSlug(e.target.value)}
                  placeholder="crystal-runner-3d"
                  required
                />
              </label>
              <label>
                游戏名称
                <input value={name} onChange={(e) => setName(e.target.value)} placeholder="星晶追猎 3D" required />
              </label>
            </div>
            <label>
              一句话定位与玩法说明
              <textarea
                rows={2}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="第三人称 3D 动作解谜，使用 Blender PBR 场景与代码合成空间音效..."
              />
            </label>
            <label>
              GitHub 远程仓库 URL（留空且开启自动建仓时，由算力节点自动建仓并推送）
              <input
                value={repoUrl}
                onChange={(e) => setRepoUrl(e.target.value)}
                placeholder="git@github.com:PhongFeng/crystal-runner-3d.git"
              />
            </label>
            <label className="row" style={{ gridAutoFlow: 'column', justifyContent: 'start' }}>
              <input
                type="checkbox"
                checked={autoCreate}
                onChange={(e) => setAutoCreate(e.target.checked)}
                style={{ width: 'auto' }}
              />
              <span>若未填写远程 URL，自动在 GitHub 创建独立游戏仓库并推送初始模板</span>
            </label>
            {createMut.error && <div className="error-banner">{(createMut.error as Error).message}</div>}
            <button className="btn primary" type="submit" disabled={createMut.isPending}>
              {createMut.isPending ? '创建并派发初始化任务...' : '创建项目并初始化 Godot 3D 仓库'}
            </button>
          </form>
        </div>

        <div className="card">
          <div className="card-head">
            <h3>游戏仓库列表</h3>
            <span className="muted">{projects.data?.length || 0} 款游戏</span>
          </div>
          <div className="stack">
            {projects.data?.map((p) => (
              <div
                key={p.id}
                className="card"
                style={{
                  padding: 14,
                  cursor: 'pointer',
                  borderColor: current?.id === p.id ? 'var(--mint)' : undefined,
                  background: '#0a111f',
                }}
                onClick={() => onSelectProject(p)}
              >
                <div className="row" style={{ justifyContent: 'space-between' }}>
                  <strong>{p.name}</strong>
                  <div className="row">
                    <span className={`pill ${p.bootstrapped ? 'ok' : 'warn'}`}>
                      {p.bootstrapped ? '已初始化' : '初始化中'}
                    </span>
                    <span className="pill info">{p.phase}</span>
                  </div>
                </div>
                <p className="muted" style={{ marginTop: 4 }}>
                  {p.description || p.slug}
                </p>
                <div className="row mono muted" style={{ marginTop: 8 }}>
                  <span>{p.repo_url || '本地仓（待绑定远程）'}</span>
                  {p.main_sha && <span>main@{p.main_sha.slice(0, 8)}</span>}
                </div>
              </div>
            ))}
            {!projects.data?.length && <p className="muted">还没有游戏项目，先在左侧创建第一款 3D 游戏。</p>}
          </div>
        </div>
      </div>

      {current && (
        <div className="card">
          <div className="card-head">
            <div>
              <h3>{current.name} · 仓库文档与项目记忆快照</h3>
              <p className="muted mono">
                {current.repo_url || current.slug} {current.main_sha ? `· HEAD ${current.main_sha.slice(0, 8)}` : ''}
              </p>
            </div>
            <div className="row">
              {docKeys.map((k) => (
                <button
                  key={k}
                  className={`btn ${selectedDoc === k ? 'primary' : ''}`}
                  onClick={() => setSelectedDoc(k)}
                >
                  {k}
                </button>
              ))}
              <button
                className={`btn ${selectedDoc === '__memory__' ? 'primary' : ''}`}
                onClick={() => setSelectedDoc('__memory__')}
              >
                .smitharness/memory.md
              </button>
            </div>
          </div>
          <pre className="pre-doc mono">
            {selectedDoc === '__memory__'
              ? current.memory_md || '（暂无项目记忆）'
              : docsMap[selectedDoc] || docsMap[docKeys[0]] || '（等待算力节点初始化并同步仓库文档快照）'}
          </pre>
        </div>
      )}
    </div>
  );
}
