from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import threading
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Protocol


EventCallback = Callable[[str, str], None]


@dataclass
class AgentQuota:
    remaining: float
    unit: str
    label: str = ""
    window_minutes: int = 0
    resets_at: int = 0

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"remaining": self.remaining, "unit": self.unit}
        if self.label:
            d["label"] = self.label
        if self.window_minutes:
            d["window_minutes"] = self.window_minutes
        if self.resets_at:
            d["resets_at"] = self.resets_at
        return d


@dataclass
class AgentStatus:
    installed: bool = False
    account: str = ""
    version: str = ""
    quotas: list[AgentQuota] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "installed": self.installed,
            "account": self.account,
            "version": self.version,
            "quotas": [q.to_dict() for q in self.quotas],
        }


@dataclass
class AgentRunResult:
    exit_code: int
    final_text: str
    duration_ms: int
    tool_calls: int = 0
    errors: list[str] = field(default_factory=list)


class SubagentAdapter(Protocol):
    agent_id: str
    display_name: str

    def probe(self) -> AgentStatus: ...

    def run(
        self,
        cwd: Path,
        prompt: str,
        *,
        read_only: bool = False,
        timeout_sec: int = 3600,
        emit: EventCallback | None = None,
    ) -> AgentRunResult: ...


def _system_proxy_env() -> dict[str, str]:
    """Read OS-configured HTTP/HTTPS proxies (e.g. macOS SystemConfiguration / Shadowrocket) for CLI subagents."""
    try:
        proxies = urllib.request.getproxies()
    except Exception:
        return {}
    out: dict[str, str] = {}
    http_p = proxies.get("http")
    https_p = proxies.get("https") or http_p
    if http_p:
        out["HTTP_PROXY"] = http_p
        out["http_proxy"] = http_p
    if https_p:
        out["HTTPS_PROXY"] = https_p
        out["https_proxy"] = https_p
    if out:
        no_proxy = "localhost,127.0.0.1,::1,.local,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"
        out["NO_PROXY"] = no_proxy
        out["no_proxy"] = no_proxy
    return out


def sanitized_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Strip SMITHARNESS_* secrets and propagate OS system proxies before spawning third-party subagent CLIs."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("SMITHARNESS_")}
    if not any(k in env for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy")):
        for k, v in _system_proxy_env().items():
            env.setdefault(k, v)
    if extra:
        env.update(extra)
    return env


def resolve_live_mcp_servers() -> dict[str, Any]:
    """Return active on-demand MCP servers (Blender MCP and/or UE 5.9 official MCP) for the current task run."""
    servers: dict[str, Any] = {}
    blender_port = os.environ.get("BLENDER_MCP_PORT", "").strip()
    if blender_port:
        exe_name = "mcp-for-blender.exe" if os.name == "nt" else "mcp-for-blender"
        venv_bin = Path(sys.executable).resolve().parent / exe_name
        exe = str(venv_bin) if venv_bin.exists() else shutil.which("mcp-for-blender")
        if exe:
            servers["blender"] = {
                "command": exe,
                "env": {
                    "BLENDER_HOST": "localhost",
                    "BLENDER_PORT": blender_port,
                    "DISABLE_TELEMETRY": "true",
                },
            }
    unreal_url = os.environ.get("UNREAL_MCP_URL", "").strip()
    if unreal_url:
        servers["unreal"] = {"type": "http", "url": unreal_url}
    return servers


def _terminate_proc_tree(proc: subprocess.Popen[str]) -> None:
    if proc.poll() is not None:
        return
    try:
        if os.name != "nt":
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        else:
            proc.kill()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def run_streaming_cli(
    cmd: list[str],
    *,
    cwd: Path,
    stdin_text: str,
    timeout_sec: int,
    parse_stdout_line: Callable[[str], None],
    emit: EventCallback | None = None,
    env: dict[str, str] | None = None,
) -> int:
    popen_kwargs: dict[str, Any] = {
        "cwd": str(cwd),
        "stdin": subprocess.PIPE,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "env": env or sanitized_env(),
    }
    if os.name != "nt":
        popen_kwargs["start_new_session"] = True

    proc = subprocess.Popen(cmd, **popen_kwargs)
    assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None

    timed_out = threading.Event()

    def _on_timeout() -> None:
        timed_out.set()
        _terminate_proc_tree(proc)

    watchdog = threading.Timer(max(1.0, float(timeout_sec)), _on_timeout)
    watchdog.daemon = True
    watchdog.start()

    def _feed_stdin() -> None:
        assert proc.stdin is not None
        try:
            proc.stdin.write(stdin_text)
        except OSError:
            pass
        finally:
            try:
                proc.stdin.close()
            except OSError:
                pass

    def _drain_stderr() -> None:
        assert proc.stderr is not None
        try:
            for line in proc.stderr:
                text = line.rstrip("\r\n")
                if text and emit:
                    emit("diagnostic", text)
        except OSError:
            pass

    stdin_thread = threading.Thread(target=_feed_stdin, daemon=True)
    stderr_thread = threading.Thread(target=_drain_stderr, daemon=True)
    stdin_thread.start()
    stderr_thread.start()

    try:
        for line in proc.stdout:
            text = line.rstrip("\r\n")
            if text:
                parse_stdout_line(text)
        code = proc.wait(timeout=max(5.0, float(timeout_sec)))
    except subprocess.TimeoutExpired:
        timed_out.set()
        _terminate_proc_tree(proc)
        try:
            proc.wait(timeout=5)
        except Exception:
            pass
        code = 124
    finally:
        watchdog.cancel()
        if timed_out.is_set():
            _terminate_proc_tree(proc)
            try:
                proc.wait(timeout=5)
            except Exception:
                pass
        try:
            proc.stdout.close()
        except OSError:
            pass
        try:
            proc.stderr.close()
        except OSError:
            pass
        stdin_thread.join(timeout=2)
        stderr_thread.join(timeout=3)

    if timed_out.is_set():
        if emit:
            emit("error", f"Subagent timed out after {timeout_sec}s")
        return 124
    return code
