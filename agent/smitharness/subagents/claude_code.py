from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from .base import AgentRunResult, AgentStatus, EventCallback, run_streaming_cli, sanitized_env


class ClaudeCodeAdapter:
    """First-class adapter for Anthropic Claude Code CLI (claude -p --output-format stream-json --verbose)."""

    agent_id = "claude-code"
    display_name = "Claude Code"

    def __init__(self, command: str) -> None:
        self.command = command

    def _resolve_cmd(self) -> str | None:
        if self.command:
            expanded = Path(os.path.expanduser(self.command))
            if expanded.exists():
                return str(expanded)
        for name in (self.command, "claude"):
            if name:
                found = shutil.which(name)
                if found:
                    return found
        for candidate in (
            Path.home() / ".local" / "bin" / "claude",
            Path.home() / ".claude" / "local" / "claude",
            Path("/opt/homebrew/bin/claude"),
            Path("/usr/local/bin/claude"),
        ):
            if candidate.exists():
                return str(candidate)
        return None

    @staticmethod
    def _live_mcp_config() -> str | None:
        """Build inline MCP config for on-demand Blender MCP and/or UE 5.9 official MCP when active for this run."""
        servers: dict[str, Any] = {}
        blender_port = os.environ.get("BLENDER_MCP_PORT", "").strip()
        if blender_port:
            venv_bin = Path(sys.executable).resolve().parent / "mcp-for-blender"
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
        if not servers:
            return None
        return json.dumps({"mcpServers": servers}, separators=(",", ":"))

    @staticmethod
    def _has_api_token(env: dict[str, str]) -> bool:
        if env.get("ANTHROPIC_API_KEY", "").strip() or env.get("ANTHROPIC_AUTH_TOKEN", "").strip():
            return True
        settings_path = Path.home() / ".claude" / "settings.json"
        if not settings_path.exists():
            return False
        try:
            cfg = json.loads(settings_path.read_text(encoding="utf-8"))
            cfg_env = cfg.get("env") if isinstance(cfg, dict) else None
            if isinstance(cfg_env, dict):
                return bool(
                    str(cfg_env.get("ANTHROPIC_API_KEY") or "").strip()
                    or str(cfg_env.get("ANTHROPIC_AUTH_TOKEN") or "").strip()
                )
        except Exception:
            pass
        return False

    def probe(self) -> AgentStatus:
        exe = self._resolve_cmd()
        if not exe:
            return AgentStatus(installed=False)
        status = AgentStatus(installed=True)
        env = sanitized_env()
        try:
            ver = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=8, env=env)
            if ver.returncode == 0:
                lines = [ln.strip() for ln in ver.stdout.splitlines() if ln.strip()]
                if lines:
                    status.version = lines[0]
        except Exception:
            pass

        try:
            st = subprocess.run([exe, "auth", "status"], capture_output=True, text=True, timeout=10, env=env)
            parsed: dict[str, Any] | None = None
            if st.stdout.strip():
                try:
                    raw = json.loads(st.stdout)
                    if isinstance(raw, dict):
                        parsed = raw
                except json.JSONDecodeError:
                    parsed = None
            if parsed is not None:
                if parsed.get("loggedIn") is True:
                    status.account = "signed_in"
                elif self._has_api_token(env):
                    status.account = "api_key"
                else:
                    status.account = "auth_required"
            elif st.returncode == 0:
                status.account = "signed_in"
            elif self._has_api_token(env):
                status.account = "api_key"
            else:
                status.account = "auth_required"
        except Exception:
            if self._has_api_token(env):
                status.account = "api_key"
        return status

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
            return AgentRunResult(exit_code=127, final_text="", duration_ms=0, errors=["claude CLI not found"])

        cmd = [exe, "-p", "--output-format", "stream-json", "--verbose", "--no-session-persistence"]
        if read_only:
            cmd.extend(
                [
                    "--permission-mode",
                    "dontAsk",
                    "--tools",
                    "Read,Glob,Grep",
                    "--strict-mcp-config",
                    "--mcp-config",
                    '{"mcpServers":{}}',
                ]
            )
        else:
            cmd.extend(["--permission-mode", "bypassPermissions"])
            live_mcp = self._live_mcp_config()
            if live_mcp:
                cmd.extend(["--mcp-config", live_mcp])
            blender_skills_dir = Path.home() / ".smitharness" / "vendor" / "blender-skills"
            if blender_skills_dir.exists():
                cmd.extend(["--plugin-dir", str(blender_skills_dir)])

        messages: list[str] = []
        final_result = ""
        errors: list[str] = []
        tool_calls = 0

        def _parse(line: str) -> None:
            nonlocal final_result, tool_calls
            try:
                data: dict[str, Any] = json.loads(line)
            except json.JSONDecodeError:
                return
            typ = data.get("type")
            if typ == "assistant":
                content = (data.get("message") or {}).get("content") or []
                for item in content:
                    if not isinstance(item, dict):
                        continue
                    itype = item.get("type")
                    if itype == "text":
                        text = str(item.get("text") or "")
                        if text:
                            messages.append(text)
                            if emit:
                                emit("agent", text)
                    elif itype == "tool_use":
                        tool_calls += 1
                        if emit:
                            name = str(item.get("name") or "tool")
                            inp = item.get("input") if isinstance(item.get("input"), dict) else {}
                            target = inp.get("command") or inp.get("file_path") or inp.get("path") or ""
                            emit("tool", f"{name}: {target}"[:240] if target else name)
            elif typ == "result":
                res = str(data.get("result") or "")
                subtype = str(data.get("subtype") or "")
                raw_errors = data.get("errors") or []
                err_list = [str(e) for e in raw_errors if e] if isinstance(raw_errors, list) else []
                err_msg = str(data.get("error_message") or "")
                if data.get("is_error") or subtype.startswith("error"):
                    detail = res or "; ".join(err_list) or err_msg or "claude-code reported an error result"
                    errors.append(detail)
                    if emit:
                        emit("error", detail)
                else:
                    final_result = res
                    if emit and res:
                        emit("result", res)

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
        final_text = final_result or (messages[-1] if messages else "")
        if rc == 0 and errors:
            rc = 1
        return AgentRunResult(
            exit_code=rc,
            final_text=final_text,
            duration_ms=duration_ms,
            tool_calls=tool_calls,
            errors=errors,
        )
