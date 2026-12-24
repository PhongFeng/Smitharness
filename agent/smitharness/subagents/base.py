from __future__ import annotations

import os
import subprocess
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


def sanitized_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Strip SMITHARNESS_* secrets before spawning third-party subagent CLIs."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("SMITHARNESS_")}
    if extra:
        env.update(extra)
    return env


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
    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env or sanitized_env(),
    )
    assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None

    try:
        proc.stdin.write(stdin_text)
        proc.stdin.close()
    except BrokenPipeError:
        pass

    import threading

    def _drain_stderr() -> None:
        assert proc.stderr is not None
        for line in proc.stderr:
            text = line.rstrip("\r\n")
            if text and emit:
                emit("diagnostic", text)

    stderr_thread = threading.Thread(target=_drain_stderr, daemon=True)
    stderr_thread.start()

    try:
        for line in proc.stdout:
            text = line.rstrip("\r\n")
            if text:
                parse_stdout_line(text)
        code = proc.wait(timeout=timeout_sec)
    except subprocess.TimeoutExpired:
        proc.kill()
        code = 124
        if emit:
            emit("error", f"Subagent timed out after {timeout_sec}s")
    finally:
        stderr_thread.join(timeout=3)
    return code
