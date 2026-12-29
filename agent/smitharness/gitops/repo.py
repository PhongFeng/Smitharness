from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import httpx

from smitharness.config import AgentConfig
from smitharness.engines import get_engine_adapter


def _run_git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=check,
    )


def ensure_github_repo(
    cfg: AgentConfig,
    slug: str,
    description: str,
    visibility: str | None = None,
    engine: str = "godot",
) -> str:
    """Create a GitHub repository via Fine-grained PAT when auto_create_repo is enabled."""
    token = cfg.read_github_token()
    if not token:
        raise RuntimeError(
            f"auto_create_repo requested for '{slug}', but no GitHub token found at {cfg.github.token_file} or SMITHARNESS_GITHUB_TOKEN"
        )
    owner = cfg.github.owner
    effective_visibility = (visibility or cfg.github.visibility or "private").strip().lower()
    adapter = get_engine_adapter(engine)
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    # Check if repo already exists
    check_resp = httpx.get(f"https://api.github.com/repos/{owner}/{slug}", headers=headers, timeout=20.0)
    if check_resp.status_code == 200:
        return f"git@github.com:{owner}/{slug}.git"

    create_resp = httpx.post(
        "https://api.github.com/user/repos",
        headers=headers,
        json={
            "name": slug,
            "description": description or f"{adapter.display_name} game developed with Smitharness ({slug})",
            "private": effective_visibility != "public",
            "auto_init": False,
        },
        timeout=30.0,
    )
    if create_resp.status_code not in (200, 201):
        raise RuntimeError(f"GitHub repo creation failed ({create_resp.status_code}): {create_resp.text}")
    return f"git@github.com:{owner}/{slug}.git"


def bootstrap_game_repo(
    cfg: AgentConfig,
    *,
    slug: str,
    name: str,
    description: str,
    repo_url: str,
    repo_visibility: str = "",
    default_branch: str = "main",
    auto_create_repo: bool = False,
    engine: str = "godot",
    engine_config: dict[str, Any] | None = None,
) -> tuple[Path, str, str]:
    """Initialize a game's standalone Git repo from the selected engine's starter template and sync to GitHub."""
    adapter = get_engine_adapter(engine)
    cfg.projects_dir.mkdir(parents=True, exist_ok=True)
    repo_dir = cfg.projects_dir / slug

    resolved_url = repo_url.strip()
    if not resolved_url and auto_create_repo:
        resolved_url = ensure_github_repo(cfg, slug, description, visibility=repo_visibility or None, engine=adapter.engine_id)

    if not repo_dir.exists():
        # Try cloning existing remote first if supplied
        cloned = False
        if resolved_url:
            clone = subprocess.run(
                ["git", "clone", resolved_url, str(repo_dir)],
                capture_output=True,
                text=True,
            )
            if clone.returncode == 0:
                cloned = True
        if not cloned:
            repo_dir.mkdir(parents=True, exist_ok=True)
            _run_git(repo_dir, "init", "-b", default_branch)
            if resolved_url:
                _run_git(repo_dir, "remote", "add", "origin", resolved_url)

    # Ensure git identity inside project repo
    _run_git(repo_dir, "config", "user.name", "Smitharness Agent")
    _run_git(repo_dir, "config", "user.email", "smitharness@agentrib.com")

    # Populate starter template if the engine's project marker does not exist yet
    marker_path = repo_dir / adapter.project_marker
    if not marker_path.exists():
        tpl = cfg.template_dir_for(adapter.template_name)
        if not tpl.exists():
            raise RuntimeError(f"{adapter.display_name} starter template not found at {tpl}")
        for item in tpl.rglob("*"):
            rel = item.relative_to(tpl)
            dest = repo_dir / rel
            if item.is_dir():
                dest.mkdir(parents=True, exist_ok=True)
            else:
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, dest)

        space_mode = str((engine_config or {}).get("space") or "3d").strip().lower()
        if space_mode not in ("2d", "3d", "2.5d"):
            space_mode = "3d"

        # Personalize key starter files with game name/slug/space
        for rel_file in adapter.bootstrap_placeholders:
            p = repo_dir / rel_file
            if p.exists():
                txt = p.read_text(encoding="utf-8")
                txt = (
                    txt.replace("__GAME_NAME__", name)
                    .replace("__GAME_SLUG__", slug)
                    .replace("__GAME_DESCRIPTION__", description or f"{name} — {adapter.display_name} Game")
                    .replace("__GAME_SPACE__", space_mode)
                )
                p.write_text(txt, encoding="utf-8")

        # If Smitharness Engine project has explicit engine_config overrides, patch game/engine.config.json cleanly
        if adapter.engine_id == "smitharness":
            cfg_file = repo_dir / "game" / "engine.config.json"
            if cfg_file.exists():
                try:
                    data = json.loads(cfg_file.read_text(encoding="utf-8"))
                    data["space"] = space_mode
                    if space_mode == "2d":
                        data.setdefault("budgets", {})["maxBundleMb"] = 20
                    cfg_file.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                except Exception:
                    pass

        _run_git(repo_dir, "add", "-A")
        st = _run_git(repo_dir, "status", "--porcelain").stdout.strip()
        if st:
            _run_git(repo_dir, "commit", "-m", f"chore: bootstrap {name} from {adapter.display_name} starter template")

    head_sha = _run_git(repo_dir, "rev-parse", "HEAD").stdout.strip()

    # Push to remote if configured
    if resolved_url:
        remotes = _run_git(repo_dir, "remote").stdout.split()
        if "origin" not in remotes:
            _run_git(repo_dir, "remote", "add", "origin", resolved_url)
        else:
            _run_git(repo_dir, "remote", "set-url", "origin", resolved_url)
        push = _run_git(repo_dir, "push", "-u", "origin", default_branch, check=False)
        if push.returncode != 0:
            raise RuntimeError(f"git push origin {default_branch} failed: {push.stderr.strip()}")

    return repo_dir, resolved_url, head_sha
