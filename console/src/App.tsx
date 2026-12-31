import { useEffect, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api, getStoredToken, setStoredToken } from './api/client';
import type { Project } from './api/types';
import {
  IconBrain,
  IconCpu,
  IconDoc,
  IconGitBranch,
  IconGrid,
  IconLogout,
  IconPlay,
  IconSpark,
} from './components/Icons';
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

const SUBTAB_LABELS: Record<ProjectSubTab, string> = {
  milestones: '里程碑与任务',
  builds: '构建与试玩',
  docs: '仓库与文档',
  memory: '项目记忆与经验',
};

function parseHash(): Route {
  const raw = window.location.hash.replace(/^#\/?/, '');
  const parts = raw.split('/').filter(Boolean);
  if (parts[0] === 'evolution') return { scope: 'evolution' };
  if (parts[0] === 'nodes') return { scope: 'nodes' };
  if (parts[0] === 'projects' && parts[1]) {
    const sub = parts[2];
    const subTab: ProjectSubTab =
      sub === 'builds' || sub === 'docs' || sub === 'memory' ? sub : 'milestones';
    try {
      return { scope: 'project', projectId: decodeURIComponent(parts[1]), subTab };
    } catch {
      return { scope: 'projects' };
    }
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
  const qc = useQueryClient();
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
    qc.clear();
    setAuthenticated(false);
    navigate({ scope: 'projects' });
  }

  if (checkingAuth) {
    return (
      <div className="login-shell">
        <p className="muted">验证会话中...</p>
      </div>
    );
  }

  if (!authenticated) {
    return (
      <LoginPage
        onSignedIn={() => {
          setAuthenticated(true);
        }}
      />
    );
  }

  return (
    <div className="studio-layout">
      <aside className="sidebar">
        <div>
          <a
            className="sidebar-brand"
            href="#/projects"
            onClick={(e) => {
              e.preventDefault();
              navigate({ scope: 'projects' });
            }}
          >
            <img src="/favicon.svg" alt="Smitharness" />
            <span className="brand-name">
              Smith<em>arness</em>
            </span>
          </a>

          <div className="nav-group">
            <div className="nav-section-label">平台全局</div>
            <button
              className={`nav-btn ${route.scope === 'projects' ? 'active' : ''}`}
              onClick={() => navigate({ scope: 'projects' })}
            >
              <IconGrid />
              <span>游戏项目</span>
            </button>
            <button
              className={`nav-btn ${route.scope === 'evolution' ? 'active' : ''}`}
              onClick={() => navigate({ scope: 'evolution' })}
            >
              <IconSpark />
              <span>进化与评测</span>
            </button>
            <button
              className={`nav-btn ${route.scope === 'nodes' ? 'active' : ''}`}
              onClick={() => navigate({ scope: 'nodes' })}
            >
              <IconCpu />
              <span>算力节点</span>
            </button>
          </div>

          {route.scope === 'project' && activeProject && (
            <div className="sidebar-project-box">
              <div className="nav-section-label">当前游戏工作区</div>
              <div className="sidebar-project-head">
                <span className="sidebar-project-title" title={activeProject.name}>
                  {activeProject.name}
                </span>
                <span className="pill info" style={{ fontSize: 10.5, padding: '1px 7px' }}>
                  {activeProject.phase}
                </span>
              </div>
              <button
                className={`nav-btn ${route.subTab === 'milestones' ? 'active' : ''}`}
                onClick={() => navigate({ scope: 'project', projectId: activeProject.id, subTab: 'milestones' })}
              >
                <IconGitBranch />
                <span>里程碑与任务</span>
              </button>
              <button
                className={`nav-btn ${route.subTab === 'builds' ? 'active' : ''}`}
                onClick={() => navigate({ scope: 'project', projectId: activeProject.id, subTab: 'builds' })}
              >
                <IconPlay />
                <span>构建与试玩</span>
              </button>
              <button
                className={`nav-btn ${route.subTab === 'docs' ? 'active' : ''}`}
                onClick={() => navigate({ scope: 'project', projectId: activeProject.id, subTab: 'docs' })}
              >
                <IconDoc />
                <span>仓库与文档</span>
              </button>
              <button
                className={`nav-btn ${route.subTab === 'memory' ? 'active' : ''}`}
                onClick={() => navigate({ scope: 'project', projectId: activeProject.id, subTab: 'memory' })}
              >
                <IconBrain />
                <span>项目记忆与经验</span>
              </button>
            </div>
          )}
        </div>

        <div className="sidebar-foot">
          <a className="nav-btn" href="/">
            <span>返回官网</span>
          </a>
          <button className="nav-btn" onClick={handleLogout}>
            <IconLogout />
            <span>退出登录</span>
          </button>
        </div>
      </aside>

      <div className="studio-main">
        <header className="studio-header">
          <div className="breadcrumb">
            {route.scope === 'projects' && <span className="crumb-current">游戏项目</span>}
            {route.scope === 'evolution' && <span className="crumb-current">进化与评测（全平台）</span>}
            {route.scope === 'nodes' && <span className="crumb-current">算力节点（全平台）</span>}
            {route.scope === 'project' && activeProject && (
              <>
                <button className="crumb-link" onClick={() => navigate({ scope: 'projects' })}>
                  游戏项目
                </button>
                <span className="crumb-sep">/</span>
                <select
                  aria-label="切换当前游戏"
                  className="crumb-select"
                  value={activeProject.id}
                  onChange={(e) =>
                    navigate({ scope: 'project', projectId: e.target.value, subTab: route.subTab })
                  }
                >
                  {projectList.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
                <span className="crumb-sep">/</span>
                <span className="crumb-current">{SUBTAB_LABELS[route.subTab]}</span>
              </>
            )}
          </div>
          {route.scope === 'project' && activeProject?.main_sha && (
            <span className="pill mono">main@{activeProject.main_sha.slice(0, 8)}</span>
          )}
        </header>

        <main className="studio-body">
          {route.scope === 'projects' ? (
            <ProjectsDirectoryPage
              onOpenProject={(p) => navigate({ scope: 'project', projectId: p.id, subTab: 'milestones' })}
            />
          ) : route.scope === 'project' ? (
            activeProject ? (
              <ProjectWorkspace
                key={activeProject.id}
                project={activeProject}
                subTab={route.subTab}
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
    </div>
  );
}
