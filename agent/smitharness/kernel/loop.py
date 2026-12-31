from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import httpx

from smitharness import __version__
from smitharness.client import ControlPlaneClient
from smitharness.config import AgentConfig
from smitharness.engines import EngineAdapter, UnrealEngineAdapter, all_engine_adapters, get_engine_adapter
from smitharness.evolution.critic import AestheticReviewResult, run_multimodal_aesthetic_critic
from smitharness.evolution.memory import append_lessons, read_memory, write_memory
from smitharness.evolution.scorecard import compute_scorecard
from smitharness.evolution.skills import SkillManager
from smitharness.gitops.merge_queue import MergeQueue
from smitharness.gitops.repo import bootstrap_game_repo
from smitharness.harness.audio_dsp import verify_audio_directory
from smitharness.harness.blender_mcp import BlenderMCPManager
from smitharness.harness.blender_pbr import verify_art_directory
from smitharness.harness.media_lock import probe_media_engines
from smitharness.kernel.brain import build_brain
from smitharness.kernel.context import assemble_task_prompt, read_repo_context
from smitharness.kernel.trace import TraceLogger
from smitharness.subagents import AntigravityAdapter, ClaudeCodeAdapter, CodexAdapter, QoderCNAdapter, SubagentAdapter
from smitharness.subagents.base import resolve_live_mcp_servers


def build_plan_system_prompt(adapter: EngineAdapter) -> str:
    return f"""You are Smitharness, an AI-native {adapter.display_name} game director and technical producer.
Observe the current repository, project memory, lessons, and producer goal.
Produce a small, high-signal Milestone Plan of concrete, independently verifiable tasks (typically 2 to 6 tasks, 15-60 min each).
Available disciplines: product, tech, blender_3d, audio, ui, engine_dev, qa.
Available first-class agents: "codex", "qoder-cn", "antigravity", "claude-code".
Engine-Specific Rules:
{adapter.planner_rules()}
General Rules:
1. Keep tasks focused and ordered with clear dependencies (e.g., blender_3d & audio can run in parallel after product/tech, then engine_dev/ui integrates them).
2. Do NOT create a separate Build export / Chrome QA / Scorecard execute task: Smitharness automatically appends a deterministic 'verify' task at the end of every milestone that runs asset checks, Audio DSP checks, engine checks/tests, build export, runtime QA (`.smitharness/qa_script.json`), and Scorecard v2 multimodal critique. Keep execute tasks focused on authoring docs, art/3D assets, audio, code, UI, unit tests, and qa_script.json updates.
3. Output strict JSON with schema:
{{
  "summary": "one-paragraph milestone strategy",
  "tasks": [
    {{
      "key": "short-kebab-key",
      "title": "concise task title",
      "kind": "execute",
      "discipline": "blender_3d | audio | ui | engine_dev | product | tech",
      "agent": "codex | qoder-cn | antigravity | claude-code",
      "instructions": "exact files to create/modify and verification steps",
      "acceptance_criteria": ["measurable criterion 1", "measurable criterion 2"],
      "depends_on": ["prior-key"]
    }}
  ]
}}"""


def build_reflect_system_prompt(adapter: EngineAdapter) -> str:
    skill_choices = " | ".join(adapter.reflect_skill_names())
    return f"""You are Smitharness's reflection and continuous evolution engine.
Analyze the latest build Scorecard, producer playtest feedback, and repository context ({adapter.display_name}).
Extract durable engineering/design lessons, produce a compact updated project memory (.smitharness/memory.md),
and optionally propose targeted Skill optimizations (only when backed by concrete evidence).
Output strict JSON with schema:
{{
  "memory_md": "compact updated markdown for .smitharness/memory.md (under 3500 chars)",
  "lessons": [
    {{
      "discipline": "blender_3d | audio | ui | engine_dev | qa | product | tech",
      "agent": "codex | qoder-cn | antigravity | claude-code",
      "symptom": "what went wrong or what feedback was raised",
      "root_cause": "underlying cause",
      "resolution": "concrete fix or pattern to follow",
      "check_rule": "deterministic check or rule to prevent regression"
    }}
  ],
  "skill_proposals": [
    {{
      "skill_name": "{skill_choices}",
      "rationale": "why this skill update improves pass rate or game quality",
      "diff_patch": "concise markdown bullet rules to append to SKILL.md"
    }}
  ]
}}"""


class SmitharnessAgent:
    """Minimal AI-native Agent runtime running on the compute node."""

    def __init__(
        self,
        cfg: AgentConfig,
        client: ControlPlaneClient | None = None,
        adapters: dict[str, SubagentAdapter] | None = None,
    ) -> None:
        self.cfg = cfg
        self.cfg.state_path.mkdir(parents=True, exist_ok=True)
        self.client = client
        self.adapters: dict[str, SubagentAdapter] = adapters or {
            "codex": CodexAdapter(cfg.tools.codex),
            "qoder-cn": QoderCNAdapter(cfg.tools.qoder_cn, model=cfg.tools.qoder_cn_model, vendor_dir=cfg.media.vendor_dir),
            "antigravity": AntigravityAdapter(cfg.tools.antigravity),
            "claude-code": ClaudeCodeAdapter(cfg.tools.claude_code, vendor_dir=cfg.media.vendor_dir),
        }
        self.brain = build_brain(cfg.brain, self.adapters)
        self.merge_queue = MergeQueue(cfg.worktrees_dir, ssh_key=cfg.github.ssh_key)
        self.skills = SkillManager(cfg.skills_dir, cfg.knowledge_dir)
        self._active_run_id = ""
        self._stop = threading.Event()

    def probe_capabilities(self) -> dict[str, Any]:
        engines_status = {eid: eng.probe(self.cfg).to_dict() for eid, eng in all_engine_adapters().items()}
        godot_ver = engines_status.get("godot", {}).get("version", "") or self._cmd_first_line(
            self.cfg.tools.godot, "--version"
        )
        blender_ver = self._cmd_first_line(self.cfg.tools.blender, "--background", "--version")
        chrome_bin = os.path.expanduser(self.cfg.tools.chrome or "")
        chrome_ok = bool(chrome_bin and (Path(chrome_bin).exists() or shutil.which(chrome_bin)))
        gh_ok = bool(self.cfg.read_github_token()) or Path(self.cfg.github.ssh_key).expanduser().exists()
        agents_status = {aid: ad.probe().to_dict() for aid, ad in self.adapters.items()}
        return {
            "os": platform.system().lower(),
            "arch": platform.machine().lower(),
            "agent_version": __version__,
            "brain_provider": f"{self.cfg.brain.provider}:{self.cfg.brain.default_cli_agent if self.cfg.brain.provider == 'cli' else self.cfg.brain.model}",
            "godot_version": godot_ver,
            "engines": engines_status,
            "blender_version": blender_ver,
            "chrome_ready": chrome_ok,
            "github_ready": gh_ok,
            "media_engines": probe_media_engines(self.cfg),
            "agents": agents_status,
        }

    def ping_agents(self, timeout_sec: int = 60) -> dict[str, Any]:
        """Run a lightweight read-only PONG connectivity check across all registered subagents."""
        results: dict[str, Any] = {}
        with tempfile.TemporaryDirectory(prefix="sh-ping-") as td:
            ping_dir = Path(td)
            subprocess.run(["git", "init", "-q"], cwd=str(ping_dir), check=False, capture_output=True)
            for aid, ad in self.adapters.items():
                st = ad.probe()
                if not st.installed:
                    results[aid] = {
                        "installed": False,
                        "account": st.account,
                        "version": st.version,
                        "ok": False,
                        "exit_code": 127,
                        "duration_ms": 0,
                        "reply": "",
                        "errors": [f"{aid} CLI not installed"],
                    }
                    continue
                res = ad.run(ping_dir, "Reply with exactly: PONG", read_only=True, timeout_sec=timeout_sec)
                ok = res.exit_code == 0 and bool(res.final_text.strip())
                results[aid] = {
                    "installed": True,
                    "account": st.account,
                    "version": st.version,
                    "ok": ok,
                    "exit_code": res.exit_code,
                    "duration_ms": res.duration_ms,
                    "reply": res.final_text.strip()[:200],
                    "errors": res.errors[:5],
                }
        return results

    @staticmethod
    def _cmd_first_line(exe: str, *args: str) -> str:
        if not exe:
            return ""
        expanded = os.path.expanduser(exe)
        resolved = expanded if Path(expanded).exists() else (shutil.which(expanded) or "")
        if not resolved:
            return ""
        try:
            res = subprocess.run([resolved, *args], capture_output=True, text=True, timeout=10)
            lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
            return lines[0] if lines else ""
        except Exception:
            return ""

    @staticmethod
    def _project_engine(project: dict[str, Any]) -> EngineAdapter:
        return get_engine_adapter(str(project.get("engine") or "godot"))

    def run_forever(self) -> None:
        assert self.client is not None, "ControlPlaneClient is required for daemon loop"
        caps_cache: dict[str, Any] = self.probe_capabilities()
        last_probe = time.monotonic()

        def _heartbeat_loop() -> None:
            nonlocal caps_cache, last_probe
            while not self._stop.is_set():
                try:
                    if time.monotonic() - last_probe > 120:
                        caps_cache = self.probe_capabilities()
                        last_probe = time.monotonic()
                    self.client.heartbeat(caps_cache, active_run_id=self._active_run_id)
                except Exception as exc:
                    print(f"[heartbeat] error: {exc}", flush=True)
                self._stop.wait(self.cfg.heartbeat_interval_sec)

        hb_thread = threading.Thread(target=_heartbeat_loop, daemon=True)
        hb_thread.start()
        print(f"smitharness-agent v{__version__} connected to {self.cfg.server_url}", flush=True)

        try:
            while not self._stop.is_set():
                try:
                    job = self.client.claim()
                except Exception as exc:
                    print(f"[claim] error: {exc}", flush=True)
                    self._stop.wait(self.cfg.poll_interval_sec)
                    continue

                if not job:
                    self._stop.wait(self.cfg.poll_interval_sec)
                    continue

                run_id = job["run"]["id"]
                self._active_run_id = run_id
                try:
                    result_payload = self.execute_job(job)
                    self.client.complete_run(run_id, result_payload)
                except Exception as exc:
                    self.client.emit_event(run_id, "error", f"Unhandled job failure: {exc}")
                    try:
                        self.client.complete_run(
                            run_id,
                            {"status": "failed", "exit_code": 1, "summary": str(exc)},
                        )
                    except Exception as report_exc:
                        print(f"[complete_run] failed to report error: {report_exc}", flush=True)
                finally:
                    self._active_run_id = ""
        finally:
            self._stop.set()
            hb_thread.join(timeout=5)

    def execute_job(self, job: dict[str, Any]) -> dict[str, Any]:
        run = job["run"]
        task = job["task"]
        project = job["project"]
        milestone = job.get("milestone") or {}
        run_id = run["id"]
        kind = task["kind"]
        slug = project["slug"]
        engine_adapter = self._project_engine(project)
        trace = TraceLogger(self.cfg.traces_dir / f"{run_id}.jsonl", run_id)

        def emit(ev_kind: str, msg: str, data: dict[str, Any] | None = None) -> None:
            trace.record(kind, ev_kind, msg, data)
            if self.client is not None:
                self.client.emit_event(run_id, ev_kind, msg, data)

        emit("system", f"Starting {kind} task '{task['title']}' for game '{slug}' (engine={engine_adapter.engine_id})")

        if kind == "bootstrap":
            return self._handle_bootstrap(project, engine_adapter, emit)

        # Ensure project repo exists locally
        repo_dir = self.cfg.projects_dir / slug
        if not repo_dir.exists():
            repo_dir, _, _ = bootstrap_game_repo(
                self.cfg,
                slug=slug,
                name=project["name"],
                description=project.get("description", ""),
                repo_url=project.get("repo_url", ""),
                repo_visibility=project.get("repo_visibility", ""),
                default_branch=project.get("default_branch", "main"),
                auto_create_repo=bool(project.get("auto_create_repo")),
                engine=engine_adapter.engine_id,
                engine_config=project.get("engine_config") if isinstance(project.get("engine_config"), dict) else None,
            )

        if kind == "plan":
            return self._handle_plan(repo_dir, project, milestone, task, engine_adapter, emit)
        if kind == "execute":
            return self._handle_execute(repo_dir, project, task, run_id, engine_adapter, emit)
        if kind == "verify":
            return self._handle_verify(repo_dir, project, task, run_id, engine_adapter, emit)
        if kind == "reflect":
            return self._handle_reflect(repo_dir, project, task, run_id, engine_adapter, emit)

        raise ValueError(f"Unsupported task kind: {kind}")

    def _handle_bootstrap(self, project: dict[str, Any], engine_adapter: EngineAdapter, emit: Any) -> dict[str, Any]:
        repo_dir, resolved_url, head_sha = bootstrap_game_repo(
            self.cfg,
            slug=project["slug"],
            name=project["name"],
            description=project.get("description", ""),
            repo_url=project.get("repo_url", ""),
            repo_visibility=project.get("repo_visibility", ""),
            default_branch=project.get("default_branch", "main"),
            auto_create_repo=bool(project.get("auto_create_repo")),
            engine=engine_adapter.engine_id,
            engine_config=project.get("engine_config") if isinstance(project.get("engine_config"), dict) else None,
        )
        ctx = read_repo_context(repo_dir)
        emit(
            "system",
            f"Bootstrapped {engine_adapter.display_name} repo at {repo_dir} (HEAD {head_sha[:8]}, remote={resolved_url or 'local-only'})",
        )
        return {
            "status": "succeeded",
            "exit_code": 0,
            "summary": f"Initialized {engine_adapter.display_name} starter repository at {head_sha[:8]}",
            "base_sha": head_sha,
            "commit_sha": head_sha,
            "merged_sha": head_sha,
            "repo_url": resolved_url,
            "memory_md": ctx["memory_md"],
            "docs_snapshot": ctx["docs"],
        }

    def _handle_plan(
        self,
        repo_dir: Path,
        project: dict[str, Any],
        milestone: dict[str, Any],
        task: dict[str, Any],
        engine_adapter: EngineAdapter,
        emit: Any,
    ) -> dict[str, Any]:
        ctx = read_repo_context(repo_dir)
        preferred_agent = task.get("agent") or "codex"
        user_prompt = (
            f"Game: {project['name']} (slug={project['slug']}, engine={engine_adapter.engine_id}, phase={milestone.get('phase', project.get('phase'))})\n"
            f"Milestone Title: {milestone.get('title', task['title'])}\n"
            f"Preferred Default Execution Agent: {preferred_agent} (default tasks to '{preferred_agent}' unless the producer goal explicitly requests another agent)\n"
            f"Producer Goal:\n{milestone.get('goal', task['instructions'])}\n\n"
            f"Project Memory:\n{ctx['memory_md'] or '(none)'}\n\n"
            f"Recent Lessons:\n{ctx['recent_lessons'] or '(none)'}\n\n"
            f"Repository Docs:\n{json.dumps(ctx['docs'], ensure_ascii=False)[:6000]}"
        )
        emit("system", f"Observing repository ({engine_adapter.display_name}) and drafting milestone plan via {preferred_agent}")
        plan_obj = self.brain.complete_json(
            cwd=repo_dir,
            system_prompt=build_plan_system_prompt(engine_adapter),
            user_prompt=user_prompt,
            preferred_agent=task.get("agent"),
            emit=lambda k, m: emit(k, m),
        )
        tasks_list = plan_obj.get("tasks") or []
        if not isinstance(tasks_list, list) or not tasks_list:
            raise RuntimeError("Planner returned an empty tasks list")
        emit("result", f"Proposed {len(tasks_list)} tasks for producer approval")
        return {
            "status": "succeeded",
            "exit_code": 0,
            "summary": str(plan_obj.get("summary") or f"Drafted {len(tasks_list)} tasks"),
            "plan_draft": plan_obj,
            "memory_md": ctx["memory_md"],
            "docs_snapshot": ctx["docs"],
        }

    def _handle_execute(
        self,
        repo_dir: Path,
        project: dict[str, Any],
        task: dict[str, Any],
        run_id: str,
        engine_adapter: EngineAdapter,
        emit: Any,
    ) -> dict[str, Any]:
        slug = project["slug"]
        branch = project.get("default_branch", "main")
        agent_id = task.get("agent") or "codex"
        adapter = self.adapters.get(agent_id)
        if adapter is None:
            supported = ", ".join(self.adapters.keys())
            raise RuntimeError(f"Unknown subagent '{agent_id}' (supported: {supported})")

        ws_mode = engine_adapter.workspace_mode
        wt_dir, base_sha = self.merge_queue.prepare_workspace(
            repo_dir, slug, run_id, default_branch=branch, mode=ws_mode
        )
        emit("system", f"Prepared {ws_mode} workspace at {wt_dir.name} (base {base_sha[:8]})")
        mcp_mgr = None
        blender_mcp_mgr: BlenderMCPManager | None = None
        blender_mcp_live = False
        mcp_file = wt_dir / ".mcp.json"
        mcp_file_managed = False
        prev_mcp_bytes: bytes | None = None
        prev_unreal_mcp_env = os.environ.get("UNREAL_MCP_URL")
        prev_blender_port_env = os.environ.get("BLENDER_MCP_PORT")

        def _restore_mcp_file() -> None:
            nonlocal mcp_file_managed
            if not mcp_file_managed:
                return
            mcp_file_managed = False
            if prev_mcp_bytes is not None:
                mcp_file.write_bytes(prev_mcp_bytes)
            else:
                mcp_file.unlink(missing_ok=True)

        try:
            if (
                isinstance(engine_adapter, UnrealEngineAdapter)
                and self.cfg.unreal.enable_live_mcp
                and task.get("discipline") in ("engine_dev", "godot_dev", "ui", "tech")
            ):
                uproject = engine_adapter.find_uproject(wt_dir)
                mcp_mgr = engine_adapter.make_mcp_manager(self.cfg)
                if mcp_mgr and uproject:
                    if mcp_mgr.start_for_project(uproject, emit=lambda k, m: emit(k, m)):
                        os.environ["UNREAL_MCP_URL"] = mcp_mgr.endpoint_url
                    else:
                        emit("system", "UE 5.9 live MCP unavailable; continuing in headless C++/Python mode")

            if (
                self.cfg.tools.enable_blender_live_mcp
                and task.get("discipline") == "blender_3d"
            ):
                blender_mcp_mgr = BlenderMCPManager(
                    self.cfg.tools.blender,
                    port=self.cfg.tools.blender_mcp_port,
                )
                if blender_mcp_mgr.start(emit=lambda k, m: emit(k, m)):
                    os.environ["BLENDER_MCP_PORT"] = str(blender_mcp_mgr.port)
                    blender_mcp_live = True
                else:
                    emit("system", "Blender live MCP unavailable; continuing in headless bpy/smitharness-media mode")

            live_servers = resolve_live_mcp_servers()
            if live_servers:
                existing_cfg: dict[str, Any] = {}
                if mcp_file.exists():
                    prev_mcp_bytes = mcp_file.read_bytes()
                    try:
                        parsed_mcp = json.loads(prev_mcp_bytes.decode("utf-8"))
                        if isinstance(parsed_mcp, dict):
                            existing_cfg = parsed_mcp
                    except Exception:
                        existing_cfg = {}
                merged_servers = existing_cfg.get("mcpServers")
                if not isinstance(merged_servers, dict):
                    merged_servers = {}
                    existing_cfg["mcpServers"] = merged_servers
                merged_servers.update(live_servers)
                mcp_file.write_text(json.dumps(existing_cfg, indent=2) + "\n", encoding="utf-8")
                mcp_file_managed = True

            prompt = assemble_task_prompt(
                repo_dir=wt_dir,
                skills_dir=self.cfg.skills_dir,
                task=task,
                engine=engine_adapter.engine_id,
                engine_prompt_rules=engine_adapter.prompt_rules(self.cfg, wt_dir),
                tools_hint={
                    "godot": self.cfg.tools.godot,
                    "blender": self.cfg.tools.blender,
                    "blender_mcp_live": blender_mcp_live,
                    "blender_mcp_port": self.cfg.tools.blender_mcp_port,
                    "harness_cli": shutil.which("smitharness-tool") or "smitharness-tool",
                    "media_cli": shutil.which("smitharness-media") or "smitharness-media",
                    "media_engines": probe_media_engines(self.cfg),
                },
            )
            emit("system", f"Delegating discipline={task['discipline']} ({engine_adapter.engine_id}) to {agent_id}")
            res = adapter.run(
                wt_dir,
                prompt,
                read_only=False,
                timeout_sec=self.cfg.task_timeout_sec,
                emit=lambda k, m: emit(k, m),
            )
            # Release live Editor / Blender MCP processes and restore/strip temp .mcp.json before headless gates & Git commit
            if mcp_mgr is not None:
                mcp_mgr.stop_gracefully()
            if blender_mcp_mgr is not None:
                blender_mcp_mgr.stop_gracefully()
            _restore_mcp_file()

            if res.exit_code != 0:
                wip_ref = self.merge_queue.save_wip_branch(
                    repo_dir, wt_dir, slug, task["id"], run_id, default_branch=branch
                )
                if wip_ref:
                    emit("system", f"Preserved partial worktree snapshot on recovery branch {wip_ref}")
                err_text = "; ".join(res.errors) or f"{agent_id} exited {res.exit_code}"
                if wip_ref:
                    err_text = f"{err_text} (WIP preserved at {wip_ref})"
                return {
                    "status": "failed",
                    "exit_code": res.exit_code,
                    "summary": err_text,
                    "base_sha": base_sha,
                    "metrics": {"duration_ms": res.duration_ms, "tool_calls": res.tool_calls},
                }

            # Deterministic discipline-level verification before entering Merge Queue
            gate_ok, gate_summary, gate_artifacts = self._verify_discipline_gate(
                wt_dir, project["id"], task["discipline"], run_id, engine_adapter, emit
            )
            if not gate_ok:
                wip_ref = self.merge_queue.save_wip_branch(
                    repo_dir, wt_dir, slug, task["id"], run_id, default_branch=branch
                )
                if wip_ref:
                    emit("system", f"Preserved gate-rejected worktree snapshot on recovery branch {wip_ref}")
                summary_msg = f"Harness gate rejected changes: {gate_summary}"
                if wip_ref:
                    summary_msg = f"{summary_msg} (WIP preserved at {wip_ref})"
                return {
                    "status": "failed",
                    "exit_code": 2,
                    "summary": summary_msg,
                    "base_sha": base_sha,
                    "metrics": {"duration_ms": res.duration_ms, "tool_calls": res.tool_calls},
                }

            merge = self.merge_queue.commit_and_merge(
                repo_dir,
                wt_dir,
                slug,
                run_id,
                commit_message=f"{task['discipline']}: {task['title']} ({agent_id})",
                default_branch=branch,
                mode=ws_mode,
            )
            ctx = read_repo_context(repo_dir)
            emit("system", f"Merged commit {merge.merged_sha[:8]} into {branch} (pushed={merge.pushed}, files={len(merge.changed_files)})")
            return {
                "status": "succeeded",
                "exit_code": 0,
                "summary": f"Completed & merged {len(merge.changed_files)} changed files ({merge.merged_sha[:8]}). {gate_summary}",
                "base_sha": merge.base_sha,
                "commit_sha": merge.commit_sha,
                "merged_sha": merge.merged_sha,
                "memory_md": ctx["memory_md"],
                "docs_snapshot": ctx["docs"],
                "metrics": {
                    "duration_ms": res.duration_ms,
                    "tool_calls": res.tool_calls,
                    "changed_files": len(merge.changed_files),
                    "pushed": merge.pushed,
                },
                "output_json": {"changed_files": merge.changed_files, "previews": gate_artifacts},
            }
        finally:
            if mcp_mgr is not None:
                mcp_mgr.stop_gracefully()
            if blender_mcp_mgr is not None:
                blender_mcp_mgr.stop_gracefully()
            _restore_mcp_file()
            if prev_unreal_mcp_env is None:
                os.environ.pop("UNREAL_MCP_URL", None)
            else:
                os.environ["UNREAL_MCP_URL"] = prev_unreal_mcp_env
            if prev_blender_port_env is None:
                os.environ.pop("BLENDER_MCP_PORT", None)
            else:
                os.environ["BLENDER_MCP_PORT"] = prev_blender_port_env
            self.merge_queue.cleanup_worktree(repo_dir, wt_dir, slug, run_id, default_branch=branch, mode=ws_mode)

    def _verify_discipline_gate(
        self,
        wt_dir: Path,
        project_id: str,
        discipline: str,
        run_id: str,
        engine_adapter: EngineAdapter,
        emit: Any,
    ) -> tuple[bool, str, list[dict[str, Any]]]:
        uploaded: list[dict[str, Any]] = []
        if discipline == "blender_3d":
            checks = verify_art_directory(
                wt_dir,
                blender_bin=self.cfg.tools.blender,
                render_previews=True,
                game_models_rel=engine_adapter.asset_models_rel,
            )
            for c in checks:
                if c.preview_png and self.client is not None:
                    p = wt_dir / c.preview_png
                    if p.exists():
                        art = self.client.upload_artifact(run_id, project_id, "preview_3d", p, "image/png")
                        uploaded.append({"artifact_id": art["id"], "kind": "preview_3d", "label": p.name})
                for rel_sheet in (c.animation_sheets or {}).values():
                    sp = wt_dir / rel_sheet
                    if sp.exists() and self.client is not None:
                        art = self.client.upload_artifact(run_id, project_id, "anim_sheet", sp, "image/png")
                        uploaded.append({"artifact_id": art["id"], "kind": "anim_sheet", "label": sp.name})
            failed = [c for c in checks if not c.passed]
            emit("harness", f"Blender PBR gate: {len(checks) - len(failed)}/{len(checks)} GLBs passed")
            if failed:
                return False, "; ".join(f"{Path(f.path).name}: {f.issues}" for f in failed), uploaded
            return True, f"Blender PBR verified ({len(checks)} GLB)", uploaded

        if discipline == "audio":
            checks = verify_audio_directory(wt_dir, game_audio_rel=engine_adapter.asset_audio_rel)
            for c in checks:
                if self.client is not None and Path(c.path).exists():
                    p = Path(c.path)
                    mt = "audio/ogg" if p.suffix.lower() == ".ogg" else "audio/wav"
                    art = self.client.upload_artifact(run_id, project_id, "audio", p, mt)
                    uploaded.append({"artifact_id": art["id"], "kind": "audio", "label": p.name})
                if c.preview_png and self.client is not None:
                    sp = wt_dir / c.preview_png
                    if sp.exists():
                        art = self.client.upload_artifact(run_id, project_id, "spectrogram", sp, "image/png")
                        uploaded.append({"artifact_id": art["id"], "kind": "spectrogram", "label": sp.name})
            failed = [c for c in checks if not c.passed]
            emit("harness", f"Audio DSP gate: {len(checks) - len(failed)}/{len(checks)} clips passed")
            if failed:
                return False, "; ".join(f"{Path(f.path).name}: {f.issues}" for f in failed), uploaded
            return True, f"Audio DSP verified ({len(checks)} clips)", uploaded

        if discipline in ("engine_dev", "godot_dev", "ui", "tech"):
            if engine_adapter.probe(self.cfg).available:
                ev = engine_adapter.verify_project(self.cfg, wt_dir)
                emit("harness", f"{engine_adapter.display_name} headless verify: passed={ev.passed} errors={len(ev.errors)}")
                if not ev.passed:
                    return False, "; ".join(ev.errors[:5]), uploaded
                return True, f"{engine_adapter.display_name} headless checks & tests passed", uploaded
        return True, "Discipline checks skipped/passed", uploaded

    def _handle_verify(
        self,
        repo_dir: Path,
        project: dict[str, Any],
        task: dict[str, Any],
        run_id: str,
        engine_adapter: EngineAdapter,
        emit: Any,
    ) -> dict[str, Any]:
        slug = project["slug"]
        branch = project.get("default_branch", "main")
        ws_mode = engine_adapter.workspace_mode
        wt_dir, base_sha = self.merge_queue.prepare_workspace(
            repo_dir, slug, run_id, default_branch=branch, mode=ws_mode
        )
        tmp_out = Path(tempfile.mkdtemp(prefix=f"sh-verify-{run_id}-"))
        try:
            emit("harness", "Step 1/4: Verifying 3D PBR assets & rendering turntables")
            art_checks = verify_art_directory(
                wt_dir,
                blender_bin=self.cfg.tools.blender,
                render_previews=True,
                game_models_rel=engine_adapter.asset_models_rel,
            )

            emit("harness", "Step 2/4: Verifying audio assets")
            audio_checks = verify_audio_directory(wt_dir, game_audio_rel=engine_adapter.asset_audio_rel)

            req_plat = str(task.get("required_platform") or "").strip().lower()
            emit("harness", f"Step 3/4: Running {engine_adapter.display_name} headless checks, tests & build export ({req_plat or 'default'})")
            engine_res = engine_adapter.verify_project(self.cfg, wt_dir)
            export_res = engine_adapter.export_build(self.cfg, wt_dir, tmp_out, target_platform=req_plat)

            web_qa_res = None
            if export_res.passed:
                qa_script = wt_dir / ".smitharness" / "qa_script.json"
                emit(
                    "harness",
                    f"Step 4/4: Running {engine_adapter.display_name} automated runtime QA ({qa_script.name if qa_script.exists() else 'default smoke'})",
                )
                web_qa_res = engine_adapter.run_runtime_qa(self.cfg, export_res, wt_dir, tmp_out)

            # Optional Step 5: Independent Multimodal Aesthetic Critic (skipped on zero-LLM on-demand verify)
            aesthetic_res: AestheticReviewResult | None = None
            is_on_demand = int(task.get("sequence") or 0) == 998
            if self.cfg.media.enable_aesthetic_critic and not is_on_demand and export_res.passed:
                emit("harness", "Step 5/5: Running independent Multimodal Aesthetic Critic over screenshots, 8-frame sheets & audio")
                aesthetic_res = run_multimodal_aesthetic_critic(
                    self.brain,
                    repo_dir=wt_dir,
                    project_name=project["name"],
                    web_qa=web_qa_res,
                    art_checks=art_checks,
                    audio_checks=audio_checks,
                    preferred_agent=task.get("agent") or "codex",
                    emit=lambda k, m: emit(k, m),
                )
                if aesthetic_res.enabled:
                    emit(
                        "harness",
                        f"Aesthetic Critic: {aesthetic_res.overall_score:.1f}/100 (passed={aesthetic_res.passed}, defects={len(aesthetic_res.defects)})",
                    )

            scorecard = compute_scorecard(
                engine_verify=engine_res,
                engine_export=export_res,
                web_qa=web_qa_res,
                art_checks=art_checks,
                audio_checks=audio_checks,
                aesthetic_review=aesthetic_res,
                engine_id=engine_adapter.engine_id,
            )
            emit("harness", f"Build Scorecard: {scorecard.overall_score:.1f}/100 (passed={scorecard.passed})")

            # Upload Web build ZIP, S3/R2 native deliverables, QA video, and multimodal previews
            web_artifact_id = ""
            uploaded_deliverables: list[dict[str, Any]] = []
            previews: list[dict[str, Any]] = []
            if self.client is not None:
                if export_res.zip_path and Path(export_res.zip_path).exists():
                    art = self.client.upload_artifact(
                        run_id, project["id"], "web_build", Path(export_res.zip_path), "application/zip"
                    )
                    web_artifact_id = art["id"]
                for deliv in export_res.deliverables or []:
                    item = dict(deliv)
                    lp_str = str(item.pop("local_path", "") or "")
                    if lp_str and Path(lp_str).exists():
                        lp = Path(lp_str)
                        mt = "application/vnd.android.package-archive" if lp.suffix == ".apk" else (
                            "application/gzip" if lp.name.endswith(".tar.gz") else "application/zip"
                        )
                        kind = str(item.get("kind") or "native_build")
                        try:
                            art = self.client.upload_large_artifact(
                                run_id, project["id"], kind, lp, media_type=mt
                            )
                        except httpx.HTTPStatusError as exc:
                            if exc.response.status_code == 503 and lp.stat().st_size < 100 * 1024 * 1024:
                                emit("system", f"External S3 storage unavailable (503); falling back to control-plane upload for {lp.name}")
                                art = self.client.upload_artifact(run_id, project["id"], kind, lp, mt)
                            else:
                                raise
                        item["artifact_id"] = art["id"]
                    uploaded_deliverables.append(item)
                if web_qa_res:
                    for shot in web_qa_res.screenshots:
                        p = Path(shot)
                        if p.exists():
                            a = self.client.upload_artifact(run_id, project["id"], "screenshot", p, "image/png")
                            previews.append({"artifact_id": a["id"], "kind": "screenshot", "label": p.name})
                    if web_qa_res.video_path and Path(web_qa_res.video_path).exists():
                        vp = Path(web_qa_res.video_path)
                        va = self.client.upload_artifact(run_id, project["id"], "qa_video", vp, "video/mp4")
                        previews.append({"artifact_id": va["id"], "kind": "qa_video", "label": vp.name})
                for ac in art_checks:
                    if ac.preview_png:
                        p = wt_dir / ac.preview_png
                        if p.exists():
                            a = self.client.upload_artifact(run_id, project["id"], "preview_3d", p, "image/png")
                            previews.append({"artifact_id": a["id"], "kind": "preview_3d", "label": p.name})
                    for rel_sheet in (ac.animation_sheets or {}).values():
                        sp = wt_dir / rel_sheet
                        if sp.exists():
                            a = self.client.upload_artifact(run_id, project["id"], "anim_sheet", sp, "image/png")
                            previews.append({"artifact_id": a["id"], "kind": "anim_sheet", "label": sp.name})
                for auc in audio_checks[:12]:
                    p = Path(auc.path)
                    if p.exists():
                        mt = "audio/ogg" if p.suffix.lower() == ".ogg" else "audio/wav"
                        a = self.client.upload_artifact(run_id, project["id"], "audio", p, mt)
                        previews.append({"artifact_id": a["id"], "kind": "audio", "label": p.name})
                    if auc.preview_png:
                        sp = wt_dir / auc.preview_png
                        if sp.exists():
                            a = self.client.upload_artifact(run_id, project["id"], "spectrogram", sp, "image/png")
                            previews.append({"artifact_id": a["id"], "kind": "spectrogram", "label": sp.name})
            else:
                uploaded_deliverables = [
                    {k: v for k, v in d.items() if k != "local_path"} for d in (export_res.deliverables or [])
                ]

            # Save scorecard into .smitharness/evals/ and merge so eval history lives in Git
            evals_dir = wt_dir / ".smitharness" / "evals"
            evals_dir.mkdir(parents=True, exist_ok=True)
            (evals_dir / f"{run_id}.json").write_text(
                json.dumps(scorecard.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
            )
            merge = self.merge_queue.commit_and_merge(
                repo_dir,
                wt_dir,
                slug,
                run_id,
                f"eval: record build scorecard ({scorecard.overall_score:.1f}/100)",
                default_branch=branch,
                mode=ws_mode,
            )

            return {
                "status": "succeeded" if scorecard.passed else "failed",
                "exit_code": 0 if scorecard.passed else 1,
                "summary": f"Scorecard {scorecard.overall_score:.1f}/100 | Bundle {export_res.bundle_mb:.2f} MB",
                "base_sha": base_sha,
                "commit_sha": merge.commit_sha,
                "merged_sha": merge.merged_sha,
                "build": {
                    "git_sha": base_sha,
                    "web_artifact_id": web_artifact_id,
                    "deliverables": uploaded_deliverables,
                    "scorecard": scorecard.to_dict(),
                    "previews": previews,
                    "overall_score": scorecard.overall_score,
                    "passed": scorecard.passed,
                },
            }
        finally:
            shutil.rmtree(tmp_out, ignore_errors=True)
            self.merge_queue.cleanup_worktree(repo_dir, wt_dir, slug, run_id, default_branch=branch, mode=ws_mode)

    def _handle_reflect(
        self,
        repo_dir: Path,
        project: dict[str, Any],
        task: dict[str, Any],
        run_id: str,
        engine_adapter: EngineAdapter,
        emit: Any,
    ) -> dict[str, Any]:
        slug = project["slug"]
        branch = project.get("default_branch", "main")
        ws_mode = engine_adapter.workspace_mode
        wt_dir, base_sha = self.merge_queue.prepare_workspace(
            repo_dir, slug, run_id, default_branch=branch, mode=ws_mode
        )
        try:
            ctx = read_repo_context(wt_dir)
            payload = task.get("payload") or {}
            user_prompt = (
                f"Game: {project['name']} ({slug}, engine={engine_adapter.engine_id})\n"
                f"Producer Feedback & Context:\n{task['instructions']}\n"
                f"Payload:\n{json.dumps(payload, ensure_ascii=False)}\n\n"
                f"Current .smitharness/memory.md:\n{ctx['memory_md'] or '(empty)'}\n\n"
                f"Recent Lessons:\n{ctx['recent_lessons'] or '(none)'}"
            )
            emit("system", "Running reflection pass to update project memory and propose skill improvements")
            refl = self.brain.complete_json(
                cwd=wt_dir,
                system_prompt=build_reflect_system_prompt(engine_adapter),
                user_prompt=user_prompt,
                preferred_agent=task.get("agent"),
                emit=lambda k, m: emit(k, m),
            )
            new_mem = str(refl.get("memory_md") or "").strip()
            if new_mem:
                new_mem = write_memory(wt_dir, new_mem)
            lessons = refl.get("lessons") or []
            added_lessons = append_lessons(wt_dir, lessons)

            proposals_out: list[dict[str, Any]] = []
            for sp in refl.get("skill_proposals") or []:
                sname = str(sp.get("skill_name") or "").strip()
                diff = str(sp.get("diff_patch") or "").strip()
                rationale = str(sp.get("rationale") or "").strip()
                if not sname or not diff:
                    continue
                cur_ver, _ = self.skills.current_text(sname, wt_dir)
                eval_res = self.skills.evaluate_proposal_smoke(sname, diff)
                proposals_out.append(
                    {
                        "skill_name": sname,
                        "from_version": max(cur_ver, 1),
                        "to_version": max(cur_ver, 1) + 1,
                        "rationale": rationale,
                        "diff_patch": diff,
                        "eval_summary": eval_res,
                    }
                )

            # Sync any previously approved/rolled-back skill proposals in chronological (oldest-first) order
            if self.client is not None:
                for p in reversed(self.client.list_proposals(project["id"])):
                    if p.get("status") == "approved":
                        self.skills.apply_project_skill_update(
                            wt_dir, p["skill_name"], int(p["to_version"]), p["diff_patch"], p["id"]
                        )
                    elif p.get("status") == "rolled_back":
                        self.skills.rollback_project_skill(
                            wt_dir, p["skill_name"], int(p["from_version"]), proposal_id=str(p.get("id") or "")
                        )

            merge = self.merge_queue.commit_and_merge(
                repo_dir,
                wt_dir,
                slug,
                run_id,
                f"reflect: distill {added_lessons} lessons and update project memory",
                default_branch=branch,
                mode=ws_mode,
            )
            emit("result", f"Reflection merged ({merge.merged_sha[:8]}): {added_lessons} lessons, {len(proposals_out)} skill proposals")
            return {
                "status": "succeeded",
                "exit_code": 0,
                "summary": f"Recorded {added_lessons} lessons, updated memory.md, drafted {len(proposals_out)} skill proposals",
                "base_sha": base_sha,
                "commit_sha": merge.commit_sha,
                "merged_sha": merge.merged_sha,
                "memory_md": new_mem or read_memory(repo_dir),
                "lessons": lessons,
                "proposals": proposals_out,
            }
        finally:
            self.merge_queue.cleanup_worktree(repo_dir, wt_dir, slug, run_id, default_branch=branch, mode=ws_mode)
