import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/client';
import type { Project } from '../api/types';
import { IconPlus } from '../components/Icons';

export function ProjectsDirectoryPage({ onOpenProject }: { onOpenProject: (p: Project) => void }) {
  const qc = useQueryClient();
  const [showCreate, setShowCreate] = useState(false);
  const [slug, setSlug] = useState('');
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [repoUrl, setRepoUrl] = useState('');
  const [repoVisibility, setRepoVisibility] = useState<'public' | 'private'>('private');
  const [autoCreate, setAutoCreate] = useState(true);

  const projects = useQuery({
    queryKey: ['projects'],
    queryFn: api.listProjects,
    refetchInterval: 8000,
  });

  const createMut = useMutation({
    mutationFn: api.createProject,
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ['projects'] });
      setShowCreate(false);
      setSlug('');
      setName('');
      setDescription('');
      setRepoUrl('');
      setRepoVisibility('private');
      onOpenProject(res.project);
    },
  });

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1>游戏项目</h1>
          <p>每款游戏拥有独立 Git 仓库与持续迭代工作区，点击项目卡片进入专属工作台。</p>
        </div>
        <button className="btn primary" onClick={() => setShowCreate(true)}>
          <IconPlus />
          <span>新建游戏项目</span>
        </button>
      </div>

      {projects.data?.length ? (
        <div className="project-grid">
          {projects.data.map((p) => (
            <div key={p.id} className="project-card" onClick={() => onOpenProject(p)}>
              <div className="row" style={{ justifyContent: 'space-between', alignItems: 'flex-start' }}>
                <div>
                  <h3 style={{ fontFamily: 'var(--display)', fontSize: 18 }}>{p.name}</h3>
                  <div className="mono dim" style={{ marginTop: 3 }}>
                    {p.slug}
                  </div>
                </div>
                <div className="row" style={{ gap: 6 }}>
                  <span className={`pill ${p.bootstrapped ? 'ok' : 'warn'}`}>
                    <span className="dot" />
                    {p.bootstrapped ? '就绪' : '初始化中'}
                  </span>
                  <span className="pill info">{p.phase}</span>
                </div>
              </div>

              <p className="muted" style={{ minHeight: 42, lineHeight: 1.65 }}>
                {p.description || '暂无项目简介'}
              </p>

              <div className="project-card-foot">
                <span className="mono dim" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {p.repo_url || '本地仓库（未绑定远程）'}
                </span>
                <span className="mono" style={{ color: 'var(--accent-soft)', flexShrink: 0 }}>
                  {p.main_sha ? `main@${p.main_sha.slice(0, 7)}` : '待提交'} →
                </span>
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="card" style={{ textAlign: 'center', padding: 54 }}>
          <h3 style={{ fontFamily: 'var(--display)', fontSize: 19 }}>还没有游戏项目</h3>
          <p className="muted" style={{ margin: '8px 0 20px' }}>
            创建第一个游戏项目，算力节点会自动初始化独立 Git 仓库与起步模板。
          </p>
          <button className="btn primary" onClick={() => setShowCreate(true)}>
            <IconPlus />
            <span>新建游戏项目</span>
          </button>
        </div>
      )}

      {showCreate && (
        <div className="modal-backdrop" onClick={() => !createMut.isPending && setShowCreate(false)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="card-head">
              <div>
                <h3>新建游戏项目</h3>
                <p className="muted" style={{ marginTop: 3 }}>
                  创建后自动派发初始化任务，为该项目建立独立 Git 仓库。
                </p>
              </div>
              <button className="btn ghost" onClick={() => setShowCreate(false)} disabled={createMut.isPending}>
                ✕
              </button>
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
                  repo_visibility: repoVisibility,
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
                    placeholder="my-game-project"
                    autoFocus
                    required
                  />
                </label>
                <label>
                  游戏名称
                  <input value={name} onChange={(e) => setName(e.target.value)} placeholder="项目名称" required />
                </label>
              </div>
              <label>
                一句话定位与玩法说明
                <textarea
                  rows={3}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="简述核心玩法、视觉风格与目标平台..."
                />
              </label>
              <div className="grid-2">
                <label>
                  Git 远程仓库 URL（可选）
                  <input
                    value={repoUrl}
                    onChange={(e) => setRepoUrl(e.target.value)}
                    placeholder="git@github.com:<owner>/<repo>.git"
                  />
                </label>
                <label>
                  自动建仓可见性
                  <select
                    value={repoVisibility}
                    onChange={(e) => setRepoVisibility(e.target.value as 'public' | 'private')}
                    disabled={!autoCreate || !!repoUrl.trim()}
                  >
                    <option value="private">Private（私有仓库）</option>
                    <option value="public">Public（公开仓库）</option>
                  </select>
                </label>
              </div>
              <label className="row" style={{ gridAutoFlow: 'column', justifyContent: 'start' }}>
                <input
                  type="checkbox"
                  checked={autoCreate}
                  onChange={(e) => setAutoCreate(e.target.checked)}
                  style={{ width: 'auto' }}
                />
                <span>未填写远程 URL 时，自动在 GitHub 创建独立仓库并推送初始模板</span>
              </label>
              {createMut.error && <div className="error-banner">{(createMut.error as Error).message}</div>}
              <div className="row" style={{ justifyContent: 'flex-end', marginTop: 4 }}>
                <button type="button" className="btn" onClick={() => setShowCreate(false)} disabled={createMut.isPending}>
                  取消
                </button>
                <button className="btn primary" type="submit" disabled={createMut.isPending}>
                  {createMut.isPending ? '创建中...' : '创建并进入工作区'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
