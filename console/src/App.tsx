import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api, getStoredToken, setStoredToken } from './api/client';
import type { Project } from './api/types';
import { EvolutionPage } from './pages/EvolutionPage';
import { LoginPage } from './pages/LoginPage';
import { NodePage } from './pages/NodePage';
import { ProjectsDirectoryPage } from './pages/ProjectsDirectoryPage';
import { ProjectWorkspace, type ProjectSubTab } from './pages/ProjectWorkspace';

type Route =
  | { scope: 'projects' }
  | { scope: 'project'; projectId: string; subTab: ProjectSubTab }
  | { scope: 'evolution' }
  | { scope: 'nodes' };

function parseHash(): Route {
  const raw = window.location.hash.replace(/^#\/?/, '');
  const parts = raw.split('/').filter(Boolean);
  if (parts[0] === 'evolution') return { scope: 'evolution' };
  if (parts[0] === 'nodes') return { scope: 'nodes' };
  if (parts[0] === 'projects' && parts[1]) {
    const sub = parts[2];
    const subTab: ProjectSubTab =
      sub === 'builds' || sub === 'docs' || sub === 'memory' ? sub : 'milestones';
    return { scope: 'project', projectId: decodeURIComponent(parts[1]), subTab };
  }
  return { scope: 'projects' };
}

function toHash(route: Route): string {
  if (route.scope === 'evolution') return '#/evolution';
  if (route.scope === 'nodes') return '#/nodes';
  if (route.scope === 'project') return `#/projects/${encodeURIComponent(route.projectId)}/${route.subTab}`;
  return '#/projects';
}

export function App() {
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [authenticated, setAuthenticated] = useState(false);
  const [route, setRoute] = useState<Route>(() => parseHash());

  const navigate = (next: Route) => {
    setRoute(next);
    const h = toHash(next);
    if (window.location.hash !== h) {
      window.location.hash = h;
    }
  };

  useEffect(() => {
    const onHash = () => setRoute(parseHash());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  useEffect(() => {
    const tok = getStoredToken();
    if (!tok) {
      setCheckingAuth(false);
      return;
    }
    api
      .checkAuth(tok)
      .then(() => setAuthenticated(true))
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
    refetchInterval: 10000,
  });

  const projectList: Project[] = projects.data || [];
  const activeProject: Project | undefined =
    route.scope === 'project'
      ? projectList.find((p) => p.id === route.projectId || p.slug === route.projectId)
      : undefined;

  function handleLogout() {
    setStoredToken('');
    setAuthenticated(false);
    navigate({ scope: 'projects' });
  }

  return (
    <div className="shell">
      <header className="topbar">
        <div className="row">
          <a
            className="brand"
            href={authenticated ? '#/projects' : '/'}
            onClick={(e) => {
              if (authenticated) {
                e.preventDefault();
                navigate({ scope: 'projects' });
              }
            }}
          >
            <img src="/favicon.svg" alt="Smitharness" style={{ width: 24, height: 24 }} />
            <span className="brand-name">
              Smith<em>arness</em>
            </span>
          </a>

          {/* Project switcher appears ONLY when inside a single-game workspace */}
          {authenticated && route.scope === 'project' && activeProject && (
            <>
              <span className="crumb-sep">/</span>
              <select
                aria-label="切换当前游戏"
                className="crumb-select"
                value={activeProject.id}
                onChange={(e) => {
                  const v = e.target.value;
                  if (v === '__all__') {
                    navigate({ scope: 'projects' });
                  } else {
                    navigate({ scope: 'project', projectId: v, subTab: route.subTab });
                  }
                }}
              >
                <option value="__all__">← 返回全部游戏项目</option>
                {projectList.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </>
          )}
        </div>

        {/* Clean Global Top-Level Navigation: strictly 3 global platform domains */}
        {authenticated && (
          <nav className="tabs">
            <button
              className={`tab ${route.scope === 'projects' || route.scope === 'project' ? 'active' : ''}`}
              onClick={() => navigate({ scope: 'projects' })}
            >
              游戏项目
            </button>
            <button
              className={`tab ${route.scope === 'evolution' ? 'active' : ''}`}
              onClick={() => navigate({ scope: 'evolution' })}
            >
              进化与评测
            </button>
            <button
              className={`tab ${route.scope === 'nodes' ? 'active' : ''}`}
              onClick={() => navigate({ scope: 'nodes' })}
            >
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
              navigate({ scope: 'projects' });
            }}
          />
        ) : route.scope === 'projects' ? (
          <ProjectsDirectoryPage
            onOpenProject={(p) => navigate({ scope: 'project', projectId: p.id, subTab: 'milestones' })}
          />
        ) : route.scope === 'project' ? (
          activeProject ? (
            <ProjectWorkspace
              project={activeProject}
              subTab={route.subTab}
              onChangeSubTab={(subTab) => navigate({ scope: 'project', projectId: activeProject.id, subTab })}
              onBackToDirectory={() => navigate({ scope: 'projects' })}
              onOpenGlobalEvolution={() => navigate({ scope: 'evolution' })}
            />
          ) : (
            <div className="card">
              <p className="muted">正在加载项目，或该项目不存在。</p>
              <button className="btn" style={{ marginTop: 12 }} onClick={() => navigate({ scope: 'projects' })}>
                返回项目列表
              </button>
            </div>
          )
        ) : route.scope === 'evolution' ? (
          <EvolutionPage
            projects={projectList}
            onOpenProjectMemory={(projectId) => navigate({ scope: 'project', projectId, subTab: 'memory' })}
          />
        ) : (
          <NodePage />
        )}
      </main>
    </div>
  );
}
