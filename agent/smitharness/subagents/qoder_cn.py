from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from .base import AgentRunResult, AgentStatus, EventCallback, run_streaming_cli, sanitized_env


class QoderCNAdapter:
    """First-class adapter for Qoder CN CLI (qoderclicn -p --output-format stream-json)."""

    agent_id = "qoder-cn"
    display_name = "Qoder CN"

    def __init__(self, command: str) -> None:
        self.command = command

    def _resolve_cmd(self) -> str | None:
        if self.command and Path(self.command).exists():
            return self.command
        for name in (self.command, "qoderclicn", "qodercn"):
            if name:
                found = shutil.which(name)
                if found:
                    return found
        return None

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
            st = subprocess.run(
                [exe, "status", "--output", "json"],
                capture_output=True,
                text=True,
                timeout=10,
                env=sanitized_env(),
            )
            if st.returncode == 0:
                info = json.loads(st.stdout)
                if info.get("logged_in"):
                    status.account = "signed_in"
                else:
                    status.account = "auth_required"
        except Exception:
            pass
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
            return AgentRunResult(exit_code=127, final_text="", duration_ms=0, errors=["qoderclicn CLI not found"])

        cmd = [exe, "-p", "--output-format", "stream-json"]
        if read_only:
            cmd.extend(["--tools=Read,Glob,Grep", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}'])
        else:
            cmd.extend(["--permission-mode", "accept_edits", "--allowed-mcp-server-names", "blender"])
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
                            emit("tool", str(item.get("name") or "tool"))
            elif typ == "result":
                res = str(data.get("result") or "")
                subtype = str(data.get("subtype") or "")
                if data.get("is_error") or subtype.startswith("error"):
                    errors.append(res or "qoder-cn reported an error result")
                    if emit:
                        emit("error", res)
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
