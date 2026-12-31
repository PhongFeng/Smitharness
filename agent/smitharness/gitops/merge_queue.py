from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

WorkspaceMode = Literal["worktree", "persistent"]

# Heavy engine build/shader caches preserved across persistent branch resets (e.g., Unreal Engine 5.9)
PERSISTENT_CACHE_EXCLUDES: tuple[str, ...] = (
    "Intermediate/",
    "Binaries/",
    "DerivedDataCache/",
    "Saved/",
    "game/Intermediate/",
    "game/Binaries/",
    "game/DerivedDataCache/",
    "game/Saved/",
)


@dataclass
class MergeResult:
    base_sha: str
    commit_sha: str
    merged_sha: str
    pushed: bool
    changed_files: list[str]


def git_ssh_env(ssh_key: str = "") -> dict[str, str]:
    env = dict(os.environ)
    if ssh_key:
        kp = Path(os.path.expanduser(ssh_key))
        if kp.exists():
            env["GIT_SSH_COMMAND"] = f"ssh -i {shlex.quote(str(kp))} -o IdentitiesOnly=yes"
    return env


class MergeQueue:
    """Serializes workspace checkout (isolated worktree or persistent branch), rebase, FF-merge, and remote push per project."""

    def __init__(self, worktrees_root: Path, ssh_key: str = "") -> None:
        self.worktrees_root = worktrees_root
        self.ssh_key = ssh_key
        self._locks_guard = threading.Lock()
        self._locks: dict[str, threading.Lock] = {}

    def _lock_for(self, slug: str) -> threading.Lock:
        with self._locks_guard:
            if slug not in self._locks:
                self._locks[slug] = threading.Lock()
            return self._locks[slug]

    def _git(self, cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            check=check,
            env=git_ssh_env(self.ssh_key),
        )

    def _clean_persistent_preserve_caches(self, repo_dir: Path, default_branch: str) -> None:
        self._git(repo_dir, "reset", "--hard", "HEAD", check=False)
        self._git(repo_dir, "checkout", "-f", default_branch, check=False)
        self._git(repo_dir, "reset", "--hard", default_branch, check=False)
        clean_args = ["clean", "-fd"]
        for pat in PERSISTENT_CACHE_EXCLUDES:
            clean_args.extend(["-e", pat])
        self._git(repo_dir, *clean_args, check=False)

    def create_worktree(self, repo_dir: Path, slug: str, run_id: str, default_branch: str = "main") -> tuple[Path, str]:
        with self._lock_for(slug):
            remotes = self._git(repo_dir, "remote").stdout.split()
            if "origin" in remotes:
                self._git(repo_dir, "fetch", "origin", default_branch, check=False)
                self._git(repo_dir, "checkout", default_branch, check=False)
                self._git(repo_dir, "merge", "--ff-only", f"origin/{default_branch}", check=False)

            base_sha = self._git(repo_dir, "rev-parse", default_branch).stdout.strip()
            wt_dir = self.worktrees_root / slug / run_id
            if wt_dir.exists():
                self._git(repo_dir, "worktree", "remove", "--force", str(wt_dir), check=False)
                shutil.rmtree(wt_dir, ignore_errors=True)
            wt_dir.parent.mkdir(parents=True, exist_ok=True)
            branch_name = f"smitharness/{run_id}"
            self._git(repo_dir, "branch", "-D", branch_name, check=False)
            self._git(repo_dir, "worktree", "add", "-b", branch_name, str(wt_dir), base_sha)
            return wt_dir, base_sha

    def prepare_workspace(
        self,
        repo_dir: Path,
        slug: str,
        run_id: str,
        *,
        default_branch: str = "main",
        mode: WorkspaceMode = "worktree",
    ) -> tuple[Path, str]:
        if mode != "persistent":
            return self.create_worktree(repo_dir, slug, run_id, default_branch=default_branch)

        with self._lock_for(slug):
            self._clean_persistent_preserve_caches(repo_dir, default_branch)
            remotes = self._git(repo_dir, "remote").stdout.split()
            if "origin" in remotes:
                self._git(repo_dir, "fetch", "origin", default_branch, check=False)
                self._git(repo_dir, "merge", "--ff-only", f"origin/{default_branch}", check=False)

            base_sha = self._git(repo_dir, "rev-parse", default_branch).stdout.strip()
            branch_name = f"smitharness/{run_id}"
            self._git(repo_dir, "branch", "-D", branch_name, check=False)
            self._git(repo_dir, "checkout", "-b", branch_name, base_sha)
            return repo_dir, base_sha

    def commit_and_merge(
        self,
        repo_dir: Path,
        wt_dir: Path,
        slug: str,
        run_id: str,
        commit_message: str,
        default_branch: str = "main",
        mode: WorkspaceMode = "worktree",
    ) -> MergeResult:
        """Commit workspace changes, fetch/rebase onto latest main, merge cleanly, and push to remote."""
        with self._lock_for(slug):
            base_sha = self._git(repo_dir, "rev-parse", default_branch).stdout.strip()
            self._git(wt_dir, "add", "-A")
            status = self._git(wt_dir, "status", "--porcelain").stdout.strip()
            changed_files: list[str] = []
            if status:
                self._git(wt_dir, "commit", "-m", commit_message)

            commit_sha = self._git(wt_dir, "rev-parse", "HEAD").stdout.strip()
            if commit_sha == base_sha:
                return MergeResult(
                    base_sha=base_sha,
                    commit_sha=commit_sha,
                    merged_sha=base_sha,
                    pushed=False,
                    changed_files=[],
                )

            diff_out = self._git(wt_dir, "diff", "--name-only", f"{base_sha}..{commit_sha}").stdout
            changed_files = [ln.strip() for ln in diff_out.splitlines() if ln.strip()]

            remotes = self._git(repo_dir, "remote").stdout.split()
            rebase_target = default_branch
            if "origin" in remotes:
                fetch = self._git(repo_dir, "fetch", "origin", default_branch, check=False)
                if fetch.returncode == 0:
                    has_remote_ref = self._git(repo_dir, "rev-parse", "--verify", f"origin/{default_branch}", check=False)
                    if has_remote_ref.returncode == 0:
                        rebase_target = f"origin/{default_branch}"

            # Rebase onto latest main (or origin/main) inside workspace so merge is linear
            rebase = self._git(wt_dir, "rebase", rebase_target, check=False)
            if rebase.returncode != 0:
                self._git(wt_dir, "rebase", "--abort", check=False)
                raise RuntimeError(f"Merge queue rebase conflict on {rebase_target}: {rebase.stderr.strip()}")

            rebased_sha = self._git(wt_dir, "rev-parse", "HEAD").stdout.strip()
            self._git(repo_dir, "checkout", default_branch)
            prev_main_sha = self._git(repo_dir, "rev-parse", default_branch).stdout.strip()
            self._git(repo_dir, "merge", "--ff-only", rebased_sha)
            merged_sha = self._git(repo_dir, "rev-parse", default_branch).stdout.strip()

            pushed = False
            if "origin" in remotes:
                push = self._git(repo_dir, "push", "origin", default_branch, check=False)
                if push.returncode != 0:
                    # Roll local main back so it never diverges permanently from origin/main
                    self._git(repo_dir, "reset", "--hard", prev_main_sha, check=False)
                    raise RuntimeError(f"git push origin {default_branch} failed: {push.stderr.strip()}")
                pushed = True

            if mode == "persistent":
                self._git(repo_dir, "branch", "-D", f"smitharness/{run_id}", check=False)

            return MergeResult(
                base_sha=base_sha,
                commit_sha=commit_sha,
                merged_sha=merged_sha,
                pushed=pushed,
                changed_files=changed_files,
            )

    def save_wip_branch(
        self,
        repo_dir: Path,
        wt_dir: Path,
        slug: str,
        task_id: str,
        run_id: str,
        default_branch: str = "main",
    ) -> str | None:
        """Preserve dirty/unmerged workspace progress onto wip/<task_id> before cleanup on non-gate failures."""
        with self._lock_for(slug):
            if not wt_dir.exists():
                return None
            self._git(wt_dir, "add", "-A", check=False)
            status = self._git(wt_dir, "status", "--porcelain", check=False).stdout.strip()
            if status:
                self._git(wt_dir, "commit", "-m", f"wip: preserve partial work from {task_id} ({run_id})", check=False)
            head = self._git(wt_dir, "rev-parse", "HEAD", check=False).stdout.strip()
            base = self._git(repo_dir, "rev-parse", default_branch, check=False).stdout.strip()
            if not head or head == base:
                return None
            wip_branch = f"wip/{task_id}"
            self._git(repo_dir, "branch", "-f", wip_branch, head, check=False)
            return f"{wip_branch}@{head[:8]}"

    def cleanup_worktree(
        self,
        repo_dir: Path,
        wt_dir: Path,
        slug: str,
        run_id: str,
        default_branch: str = "main",
        mode: WorkspaceMode = "worktree",
    ) -> None:
        with self._lock_for(slug):
            if mode == "persistent":
                self._clean_persistent_preserve_caches(repo_dir, default_branch)
                self._git(repo_dir, "branch", "-D", f"smitharness/{run_id}", check=False)
                return
            self._git(repo_dir, "worktree", "remove", "--force", str(wt_dir), check=False)
            shutil.rmtree(wt_dir, ignore_errors=True)
            self._git(repo_dir, "branch", "-D", f"smitharness/{run_id}", check=False)
