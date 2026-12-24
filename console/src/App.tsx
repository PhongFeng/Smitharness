import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api, getStoredToken, setStoredToken } from './api/client';
import type { Project } from './api/types';
import { BuildsPlaytestPage } from './pages/BuildsPlaytestPage';
import { EvolutionPage } from './pages/EvolutionPage';
import { LoginPage } from './pages/LoginPage';
import { MilestoneStudioPage } from './pages/MilestoneStudioPage';
import { NodePage } from './pages/NodePage';
import { ProjectsPage } from './pages/ProjectsPage';

type Tab = 'projects' | 'studio' | 'builds' | 'evolution' | 'nodes';

export function App() {
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [authenticated, setAuthenticated] = useState(false);
  const [tab, setTab] = useState<Tab>('projects');
  const [selectedProjectId, setSelectedProjectId] = useState('');

  useEffect(() => {
    const tok = getStoredToken();
    if (!tok) {
      setCheckingAuth(false);
      return;
    }
    api
      .checkAuth(tok)
      .then(() => {
        setAuthenticated(true);
      })
      .catch(() => {
        setStoredToken('');
        setAuthenticated(false);
      })
      .finally(() => setCheckingAuth(false));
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
    setTab('projects');
  }

  return (
    <div className="shell">
      <header className="topbar">
        <div className="row">
          <a className="brand" href="/">
            <img src="/favicon.svg" alt="Smitharness" style={{ width: 24, height: 24 }} />
            <span className="brand-name">
              Smith<em>arness</em>
            </span>
          </a>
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

        {authenticated && (
          <nav className="tabs">
            <button className={`tab ${tab === 'projects' ? 'active' : ''}`} onClick={() => setTab('projects')}>
              游戏项目
            </button>
            <button className={`tab ${tab === 'studio' ? 'active' : ''}`} onClick={() => setTab('studio')}>
              里程碑与轨迹
            </button>
            <button className={`tab ${tab === 'builds' ? 'active' : ''}`} onClick={() => setTab('builds')}>
              构建与试玩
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
          </nav>
        )}
      </header>

      <main className="main">
        {checkingAuth ? (
          <div className="login-wrap">
            <p className="muted">验证会话中...</p>
          </div>
        ) : !authenticated ? (
          <LoginPage
            onSignedIn={() => {
              setAuthenticated(true);
              setTab('projects');
            }}
          />
        ) : (
          <>
            {tab === 'projects' && (
              <ProjectsPage
                selectedProjectId={activeProject?.id || ''}
                onSelectProject={(p) => setSelectedProjectId(p.id)}
              />
            )}
            {tab === 'studio' && <MilestoneStudioPage project={activeProject} />}
            {tab === 'builds' && <BuildsPlaytestPage project={activeProject} />}
            {tab === 'evolution' && <EvolutionPage project={activeProject} />}
            {tab === 'nodes' && <NodePage />}
          </>
        )}
      </main>
    </div>
  );
}
