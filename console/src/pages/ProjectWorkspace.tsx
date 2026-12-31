import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/client';
import type { Project } from '../api/types';
import { IconArrowLeft } from '../components/Icons';
import { BuildsPlaytestPage } from './BuildsPlaytestPage';
import { MilestoneStudioPage } from './MilestoneStudioPage';

export type ProjectSubTab = 'milestones' | 'builds' | 'docs' | 'memory';

export function ProjectWorkspace({
  project,
  subTab,
  onBackToDirectory,
  onOpenGlobalEvolution,
}: {
  project: Project;
  subTab: ProjectSubTab;
  onBackToDirectory: () => void;
  onOpenGlobalEvolution: () => void;
}) {
  return (
    <div className="stack">
      <div className="workspace-banner">
        <div className="stack" style={{ gap: 5 }}>
          <div className="row">
            <h1 style={{ fontFamily: 'var(--display)', fontSize: 23, letterSpacing: '-0.025em' }}>
              {project.name}
            </h1>
            <span className="pill mono">
              {project.engine === 'smitharness'
                ? `Smitharness Engine${project.engine_config?.space ? ` · ${String(project.engine_config.space).toUpperCase()}` : ''}`
                : project.engine === 'unreal'
                  ? 'Unreal 5.9'
                  : 'Godot 4'}
            </span>
            <span className={`pill ${project.bootstrapped ? 'ok' : 'warn'}`}>
              <span className="dot" />
              {project.bootstrapped ? '仓库就绪' : '初始化中'}
            </span>
            <span className="pill info">{project.phase}</span>
          </div>
          <div className="row dim mono">
            <span>{project.repo_url || `local://${project.slug}`}</span>
            {project.main_sha && <span>· HEAD {project.main_sha.slice(0, 8)}</span>}
          </div>
        </div>
        <button className="btn" onClick={onBackToDirectory}>
          <IconArrowLeft />
          <span>全部项目</span>
        </button>
      </div>

      {subTab === 'milestones' && <MilestoneStudioPage project={project} />}
      {subTab === 'builds' && <BuildsPlaytestPage project={project} />}
      {subTab === 'docs' && <ProjectDocsTab project={project} />}
      {subTab === 'memory' && (
        <ProjectMemoryTab project={project} onOpenGlobalEvolution={onOpenGlobalEvolution} />
      )}
    </div>
  );
}

function ProjectDocsTab({ project }: { project: Project }) {
  const docsMap = project.docs_snapshot || {};
  const docKeys = Object.keys(docsMap);
  const [selected, setSelected] = useState(docKeys[0] || '');
  const activeKey = docKeys.includes(selected) ? selected : docKeys[0] || '';

  return (
    <div className="card">
      <div className="card-head">
        <div>
          <h3>仓库文档快照</h3>
          <p className="muted">同步自游戏 Git 仓库最新 main 分支的产品文档、技术文档与资源清单。</p>
        </div>
        {project.main_sha && <span className="pill mono">HEAD {project.main_sha.slice(0, 8)}</span>}
      </div>

      {docKeys.length ? (
        <div className="doc-layout">
          <div className="doc-nav">
            {docKeys.map((k) => (
              <button
                key={k}
                className={`doc-item mono ${activeKey === k ? 'active' : ''}`}
                onClick={() => setSelected(k)}
              >
                {k}
              </button>
            ))}
          </div>
          <pre className="pre-doc mono">{docsMap[activeKey]}</pre>
        </div>
      ) : (
        <p className="muted">等待算力节点完成仓库初始化并同步文档快照。</p>
      )}
    </div>
  );
}

function ProjectMemoryTab({
  project,
  onOpenGlobalEvolution,
}: {
  project: Project;
  onOpenGlobalEvolution: () => void;
}) {
  const qc = useQueryClient();

  const lessons = useQuery({
    queryKey: ['lessons', project.id],
    queryFn: () => api.listLessons(project.id),
    refetchInterval: 10000,
  });

  const proposals = useQuery({
    queryKey: ['proposals', project.id],
    queryFn: () => api.listProposals(project.id),
    refetchInterval: 10000,
  });

  const decide = useMutation({
    mutationFn: ({ id, status }: { id: string; status: 'approved' | 'rejected' | 'rolled_back' }) =>
      api.decideProposal(id, status),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['proposals'] }),
  });

  return (
    <div className="stack">
      <div className="card">
        <div className="card-head">
          <div>
            <h3>项目长期记忆（.smitharness/memory.md）</h3>
            <p className="muted">随里程碑反思自动压缩更新，受当前游戏 Git 仓库版本管控。</p>
          </div>
          <button className="btn" onClick={onOpenGlobalEvolution}>
            查看全局进化与 Agent 基准 →
          </button>
        </div>
        <pre className="pre-doc mono">{project.memory_md || '（尚未沉淀项目记忆）'}</pre>
      </div>

      <div className="card">
        <div className="card-head">
          <h3>本项目的技能优化提案</h3>
          <span className="pill">{proposals.data?.length || 0} 条</span>
        </div>
        {decide.error && (
          <div className="error-banner" style={{ marginBottom: 12 }}>
            {(decide.error as Error).message}
          </div>
        )}
        <div className="stack">
          {proposals.data?.map((p) => (
            <div key={p.id} className="sub-card">
              <div className="card-head" style={{ marginBottom: 10 }}>
                <div className="row">
                  <strong className="mono">{p.skill_name}</strong>
                  <span className="pill info mono">
                    v{p.from_version} → v{p.to_version}
                  </span>
                  <span className={`pill ${p.status === 'approved' ? 'ok' : p.status === 'pending' ? 'warn' : 'err'}`}>
                    {p.status}
                  </span>
                </div>
                <div className="row">
                  {p.status === 'pending' && (
                    <>
                      <button className="btn primary" disabled={decide.isPending} onClick={() => decide.mutate({ id: p.id, status: 'approved' })}>
                        批准升级
                      </button>
                      <button className="btn danger" disabled={decide.isPending} onClick={() => decide.mutate({ id: p.id, status: 'rejected' })}>
                        拒绝
                      </button>
                    </>
                  )}
                  {p.status === 'approved' && (
                    <button className="btn danger" disabled={decide.isPending} onClick={() => decide.mutate({ id: p.id, status: 'rolled_back' })}>
                      回滚至 v{p.from_version}
                    </button>
                  )}
                </div>
              </div>
              <p className="muted">{p.rationale}</p>
              <pre className="pre-doc mono" style={{ marginTop: 10 }}>
                {p.diff_patch}
              </pre>
            </div>
          ))}
          {!proposals.data?.length && <p className="muted">本项目暂无技能优化提案。</p>}
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <h3>本项目经验记录（.smitharness/lessons.jsonl）</h3>
          <span className="pill">{lessons.data?.length || 0} 条</span>
        </div>
        {lessons.data?.length ? (
          <table>
            <thead>
              <tr>
                <th>学科 / Agent</th>
                <th>现象</th>
                <th>根因与解法</th>
                <th>防回归规则</th>
              </tr>
            </thead>
            <tbody>
              {lessons.data.map((l) => (
                <tr key={l.id}>
                  <td>
                    <div className="row" style={{ gap: 5 }}>
                      <span className="pill">{l.discipline}</span>
                      <span className="pill info">{l.agent}</span>
                    </div>
                  </td>
                  <td>{l.symptom}</td>
                  <td>
                    <div className="dim">{l.root_cause}</div>
                    <div style={{ marginTop: 2 }}>{l.resolution}</div>
                  </td>
                  <td className="mono">{l.check_rule || '-'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="muted">提交试玩反馈并完成 Reflect 后，经验记录会在此累积。</p>
        )}
      </div>
    </div>
  );
}
