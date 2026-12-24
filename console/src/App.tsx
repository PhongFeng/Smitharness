import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api, getStoredToken, setStoredToken } from './api/client';
import type { Project } from './api/types';
import { BuildsPlaytestPage } from './pages/BuildsPlaytestPage';
import { EvolutionPage } from './pages/EvolutionPage';
import { MilestoneStudioPage } from './pages/MilestoneStudioPage';
import { NodePage } from './pages/NodePage';
import { OverviewPage } from './pages/OverviewPage';
import { ProjectsPage } from './pages/ProjectsPage';

type Tab = 'overview' | 'projects' | 'studio' | 'builds' | 'evolution' | 'nodes';

export function App() {
  const [authenticated, setAuthenticated] = useState(false);
  const [tab, setTab] = useState<Tab>('overview');
  const [selectedProjectId, setSelectedProjectId] = useState('');

  useEffect(() => {
    const tok = getStoredToken();
    if (!tok) return;
    api
      .checkAuth(tok)
      .then(() => {
        setAuthenticated(true);
        setTab('projects');
      })
      .catch(() => {
        setStoredToken('');
        setAuthenticated(false);
      });
  }, []);

  const projects = useQuery({
    queryKey: ['projects'],
    queryFn: api.listProjects,
    enabled: authenticated,
  });

  const activeProject: Project | undefined =
    projects.data?.find((p) => p.id === selectedProjectId) || projects.data?.[0];

  function handleLogout() {
    setStoredToken('');
    setAuthenticated(false);
    setTab('overview');
  }

  return (
    <div className="shell">
      <header className="topbar">
        <div className="row">
          <a className="brand" href="/">
            Smith<span>arness</span>
          </a>
          <span className="pill ok">v2 · Godot 3D</span>
          {authenticated && activeProject && (
            <select
              aria-label="当前游戏项目"
              style={{ width: 'auto', padding: '5px 10px' }}
              value={activeProject.id}
              onChange={(e) => setSelectedProjectId(e.target.value)}
            >
              {projects.data?.map((p) => (
                <option key={p.id} value={p.id}>
                  游戏: {p.name}
                </option>
              ))}
            </select>
          )}
        </div>

        <nav className="tabs">
          <button className={`tab ${tab === 'overview' ? 'active' : ''}`} onClick={() => setTab('overview')}>
            概览
          </button>
          {authenticated && (
            <>
              <button className={`tab ${tab === 'projects' ? 'active' : ''}`} onClick={() => setTab('projects')}>
                游戏项目
              </button>
              <button className={`tab ${tab === 'studio' ? 'active' : ''}`} onClick={() => setTab('studio')}>
                里程碑与轨迹
              </button>
              <button className={`tab ${tab === 'builds' ? 'active' : ''}`} onClick={() => setTab('builds')}>
                构建与 3D 试玩
              </button>
              <button className={`tab ${tab === 'evolution' ? 'active' : ''}`} onClick={() => setTab('evolution')}>
                进化与评测
              </button>
              <button className={`tab ${tab === 'nodes' ? 'active' : ''}`} onClick={() => setTab('nodes')}>
                算力节点
              </button>
              <button className="btn" onClick={handleLogout}>
                退出
              </button>
            </>
          )}
        </nav>
      </header>

      <main className="main">
        {tab === 'overview' && (
          <OverviewPage
            authenticated={authenticated}
            onSignedIn={() => {
              setAuthenticated(true);
              setTab('projects');
            }}
          />
        )}
        {authenticated && tab === 'projects' && (
          <ProjectsPage
            selectedProjectId={activeProject?.id || ''}
            onSelectProject={(p) => setSelectedProjectId(p.id)}
          />
        )}
        {authenticated && tab === 'studio' && <MilestoneStudioPage project={activeProject} />}
        {authenticated && tab === 'builds' && <BuildsPlaytestPage project={activeProject} />}
        {authenticated && tab === 'evolution' && <EvolutionPage project={activeProject} />}
        {authenticated && tab === 'nodes' && <NodePage />}
      </main>
    </div>
  );
}
