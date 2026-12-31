from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from .base import (
    AgentQuota,
    AgentRunResult,
    AgentStatus,
    EventCallback,
    resolve_live_mcp_servers,
    run_streaming_cli,
    sanitized_env,
)


class CodexAdapter:
    """First-class adapter for OpenAI Codex CLI (codex exec --json + app-server quota reporting)."""

    agent_id = "codex"
    display_name = "OpenAI Codex"

    def __init__(self, command: str) -> None:
        self.command = command

    def _resolve_cmd(self) -> str | None:
        if self.command:
            expanded = Path(os.path.expanduser(self.command))
            if expanded.exists():
                return str(expanded)
        return shutil.which(self.command or "codex")

    def probe(self) -> AgentStatus:
        exe = self._resolve_cmd()
        if not exe:
            return AgentStatus(installed=False)
        status = AgentStatus(installed=True)
        try:
            ver = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=8, env=sanitized_env())
            if ver.returncode == 0:
                status.version = ver.stdout.strip().splitlines()[0]
        except Exception:
            pass

        try:
            login = subprocess.run(
                [exe, "login", "status"], capture_output=True, text=True, timeout=8, env=sanitized_env()
            )
            if login.returncode == 0:
                status.account = "signed_in"
            else:
                status.account = "auth_required"
        except Exception:
            pass

        quota_status = self._read_usage(exe)
        if quota_status.account:
            status.account = quota_status.account
        if quota_status.quotas:
            status.quotas = quota_status.quotas
        return status

    def _read_usage(self, exe: str) -> AgentStatus:
        """Query ChatGPT rate-limit windows via codex app-server stdio JSON-RPC."""
        requests = (
            '{"id":1,"method":"initialize","params":{"clientInfo":{"name":"smitharness","version":"2.0.0"}}}\n'
            '{"method":"initialized"}\n'
            '{"id":2,"method":"account/rateLimits/read"}\n'
        )
        try:
            proc = subprocess.run(
                [exe, "app-server", "--listen", "stdio://"],
                input=requests,
                capture_output=True,
                text=True,
                timeout=10,
                env=sanitized_env(),
            )
        except Exception:
            return AgentStatus()

        for line in proc.stdout.splitlines():
            try:
                reply = json.loads(line)
            except json.JSONDecodeError:
                continue
            if str(reply.get("id")) != "2":
                continue
            result = reply.get("result") or {}
            by_limit = result.get("rateLimitsByLimitId") or {}
            limits = by_limit.get("codex") or result.get("rateLimits")
            if not isinstance(limits, dict):
                return AgentStatus()
            out = AgentStatus(installed=True, account="signed_in")
            for key in ("primary", "secondary"):
                win = limits.get(key)
                if not isinstance(win, dict) or win.get("usedPercent") is None:
                    continue
                used = float(win["usedPercent"])
                out.quotas.append(
                    AgentQuota(
                        remaining=max(0.0, 100.0 - used),
                        unit="percent",
                        window_minutes=int(win.get("windowDurationMins") or 0),
                        resets_at=int(win.get("resetsAt") or 0),
                    )
                )
            if out.quotas:
                out.account = "available"
            if limits.get("rateLimitReachedType"):
                out.account = "limited"
            elif not limits.get("credits") and any(q.remaining <= 0 for q in out.quotas):
                out.account = "limited"
            credits = limits.get("credits")
            if isinstance(credits, dict) and credits.get("balance") is not None:
                try:
                    out.quotas.append(
                        AgentQuota(remaining=float(credits["balance"]), unit="credits", label="extra_credits")
                    )
                except (TypeError, ValueError):
                    pass
            return out
        return AgentStatus()

    def run(
        self,
        cwd: Path,
        prompt: str,
        *,
        read_only: bool = False,
        timeout_sec: int = 3600,
        emit: EventCallback | None = None,
    ) -> AgentRunResult:
        exe = self._resolve_cmd()
        if not exe:
            return AgentRunResult(exit_code=127, final_text="", duration_ms=0, errors=["codex CLI not found"])

        if read_only:
            cmd = [
                exe,
                "exec",
                "--json",
                "--ephemeral",
                "--color",
                "never",
                "-c",
                'approval_policy="never"',
                "--sandbox",
                "read-only",
                "-",
            ]
        else:
            # --approve-for-me keeps workspace-write sandboxing while auto-reviewing MCP tool calls (e.g. blender/unreal MCP).
            cmd = [
                exe,
                "exec",
                "--json",
                "--ephemeral",
                "--color",
                "never",
                "--approve-for-me",
            ]
            for name, cfg in resolve_live_mcp_servers().items():
                if cfg.get("url"):
                    cmd.extend(["-c", f"mcp_servers.{name}.url={json.dumps(str(cfg['url']))}"])
                elif cfg.get("command"):
                    cmd.extend(["-c", f"mcp_servers.{name}.command={json.dumps(str(cfg['command']))}"])
                    for ek, ev in (cfg.get("env") or {}).items():
                        cmd.extend(["-c", f"mcp_servers.{name}.env.{ek}={json.dumps(str(ev))}"])
            cmd.append("-")

        messages: list[str] = []
        errors: list[str] = []
        fatal_error = False
        tool_calls = 0

        def _parse(line: str) -> None:
            nonlocal tool_calls, fatal_error
            try:
                data: dict[str, Any] = json.loads(line)
            except json.JSONDecodeError:
                return
            typ = data.get("type")
            if typ == "error":
                msg = str(data.get("message") or "")
                if msg.startswith("Reconnecting"):
                    if emit:
                        emit("diagnostic", msg)
                else:
                    errors.append(msg)
                    if emit:
                        emit("error", msg)
            elif typ == "turn.failed":
                fatal_error = True
                msg = str((data.get("error") or {}).get("message") or "turn failed")
                errors.append(msg)
                if emit:
                    emit("error", msg)
            elif typ == "item.completed":
                item = data.get("item") or {}
                itype = item.get("type")
                if itype == "agent_message":
                    text = str(item.get("text") or "")
                    if text:
                        messages.append(text)
                        if emit:
                            emit("agent", text)
                elif itype == "command_execution":
                    tool_calls += 1
                    cmd_str = str(item.get("command") or "")
                    rc = item.get("exit_code")
                    if emit:
                        emit("tool", f"$ {cmd_str}" + (f" (exit {rc})" if rc is not None else ""))
                elif itype == "file_change":
                    tool_calls += 1
                    for ch in item.get("changes") or []:
                        if emit:
                            emit("tool", f"{ch.get('kind', 'edit')} {ch.get('path', '')}")
                elif itype == "mcp_tool_call":
                    tool_calls += 1
                    srv = str(item.get("server") or "mcp")
                    tool_name = str(item.get("tool") or "call")
                    mcp_err = item.get("error")
                    if emit:
                        if mcp_err:
                            emit("error", f"mcp:{srv}.{tool_name} failed: {mcp_err}")
                        else:
                            emit("tool", f"mcp:{srv}.{tool_name}")

        t0 = time.monotonic()
        rc = run_streaming_cli(
            cmd,
            cwd=cwd,
            stdin_text=prompt,
            timeout_sec=timeout_sec,
            parse_stdout_line=_parse,
            emit=emit,
        )
        duration_ms = int((time.monotonic() - t0) * 1000)
        final_text = messages[-1] if messages else ""
        if rc == 0 and (fatal_error or (errors and not final_text)):
            rc = 1
        return AgentRunResult(
            exit_code=rc,
            final_text=final_text,
            duration_ms=duration_ms,
            tool_calls=tool_calls,
            errors=errors,
        )
