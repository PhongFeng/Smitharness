import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/client';
import type { EngineID, Project } from '../api/types';
import { IconPlus } from '../components/Icons';

const ENGINE_LABELS: Record<EngineID, string> = {
  smitharness: 'Smitharness Engine',
  godot: 'Godot 4',
  unreal: 'Unreal 5.9',
};

const UE_PLATFORMS = [
  { id: 'win64', label: 'Win64' },
  { id: 'macos', label: 'macOS' },
  { id: 'linux', label: 'Linux' },
  { id: 'android', label: 'Android' },
  { id: 'ios', label: 'iOS' },
] as const;

export function ProjectsDirectoryPage({ onOpenProject }: { onOpenProject: (p: Project) => void }) {
  const qc = useQueryClient();
  const [showCreate, setShowCreate] = useState(false);
  const [slug, setSlug] = useState('');
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [engine, setEngine] = useState<EngineID>('smitharness');
  const [spaceMode, setSpaceMode] = useState<'2d' | '3d' | '2.5d'>('3d');
  const [uePlatforms, setUePlatforms] = useState<string[]>(['win64', 'macos']);
  const [repoUrl, setRepoUrl] = useState('');
  const [repoVisibility, setRepoVisibility] = useState<'public' | 'private'>('private');
  const [autoCreate, setAutoCreate] = useState(true);

  const toggleUePlatform = (plat: string) => {
    setUePlatforms((prev) => {
      if (prev.includes(plat)) {
        return prev.length > 1 ? prev.filter((p) => p !== plat) : prev;
      }
      return [...prev, plat];
    });
  };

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
        <button
          className="btn primary"
          onClick={() => {
            createMut.reset();
            setShowCreate(true);
          }}
        >
          <IconPlus />
          <span>新建游戏项目</span>
        </button>
      </div>

      {projects.data?.length ? (
        <div className="project-grid">
          {projects.data.map((p) => (
            <div
              key={p.id}
              className="project-card"
              role="button"
              tabIndex={0}
              onClick={() => onOpenProject(p)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  onOpenProject(p);
                }
              }}
            >
              <div className="project-card-head">
                <div className="project-card-title">
                  <h3>{p.name}</h3>
                  <div className="mono dim project-card-slug" title={p.slug}>
                    {p.slug}
                  </div>
                </div>
                <div className="project-card-badges">
                  <span className="pill mono">
                    {ENGINE_LABELS[p.engine || 'godot'] || p.engine || 'Godot 4'}
                    {p.engine === 'smitharness' && p.engine_config?.space ? ` · ${p.engine_config.space.toUpperCase()}` : ''}
                  </span>
                  <span className={`pill ${p.bootstrapped ? 'ok' : 'warn'}`}>
                    <span className="dot" />
                    {p.bootstrapped ? '就绪' : '初始化中'}
                  </span>
                  <span className="pill info">{p.phase}</span>
                </div>
              </div>

              <p className="muted project-card-desc">
                {p.description || '暂无项目简介'}
              </p>

              <div className="project-card-foot">
                <span className="mono dim project-card-repo" title={p.repo_url || undefined}>
                  {p.repo_url || '本地仓库（未绑定远程）'}
                </span>
                <span className="mono project-card-sha">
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
          <button
            className="btn primary"
            onClick={() => {
              createMut.reset();
              setShowCreate(true);
            }}
          >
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
                  engine,
                  engine_config: engine === 'smitharness' ? { space: spaceMode } : {},
                  target_platforms: engine === 'unreal' ? uePlatforms : ['web'],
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
              <div className="grid-2">
                <label>
                  游戏引擎
                  <select value={engine} onChange={(e) => setEngine(e.target.value as EngineID)}>
                    <option value="smitharness">Smitharness Engine（2D/3D/2.5D AI 原生）</option>
                    <option value="godot">Godot 4（WebGL 3D 开源）</option>
                    <option value="unreal">Unreal Engine 5.9（高品质多端原生 · 需 UE 节点）</option>
                  </select>
                </label>
                {engine === 'smitharness' ? (
                  <label>
                    空间模式
                    <select value={spaceMode} onChange={(e) => setSpaceMode(e.target.value as '2d' | '3d' | '2.5d')}>
                      <option value="3d">3D（PBR + Rapier3D）</option>
                      <option value="2d">2D（Sprite/Tilemap + Rapier2D）</option>
                      <option value="2.5d">2.5D（3D 场景 + 2D 精灵混合）</option>
                    </select>
                  </label>
                ) : engine === 'unreal' ? (
                  <label>
                    目标原生平台（可多选）
                    <div className="row" style={{ gap: 8, flexWrap: 'wrap', marginTop: 6 }}>
                      {UE_PLATFORMS.map((pl) => {
                        const checked = uePlatforms.includes(pl.id);
                        return (
                          <button
                            key={pl.id}
                            type="button"
                            className={`pill mono ${checked ? 'ok' : ''}`}
                            style={{ cursor: 'pointer' }}
                            onClick={() => toggleUePlatform(pl.id)}
                          >
                            <span className="dot" />
                            {pl.label}
                          </button>
                        );
                      })}
                    </div>
                  </label>
                ) : (
                  <label>
                    目标分发平台
                    <input value="WebGL 2.0 在线试玩" disabled />
                  </label>
                )}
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
