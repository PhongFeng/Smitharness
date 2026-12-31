from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from .base import (
    AgentRunResult,
    AgentStatus,
    EventCallback,
    resolve_live_mcp_servers,
    run_streaming_cli,
    sanitized_env,
)


class QoderCNAdapter:
    """First-class adapter for Qoder CN CLI (qoderclicn -p --output-format stream-json)."""

    agent_id = "qoder-cn"
    display_name = "Qoder CN"

    def __init__(self, command: str, model: str = "", vendor_dir: str | Path | None = None) -> None:
        self.command = command
        self.model = model.strip()
        self.vendor_dir = Path(os.path.expanduser(str(vendor_dir))) if vendor_dir else (Path.home() / ".smitharness" / "vendor")
        self._detected_model: str | None = None

    def _resolve_cmd(self) -> str | None:
        if self.command:
            expanded = Path(os.path.expanduser(self.command))
            if expanded.exists():
                return str(expanded)
        for name in (self.command, "qoderclicn", "qodercn"):
            if name:
                found = shutil.which(name)
                if found:
                    return found
        return None

    def _resolve_model(self, exe: str) -> str:
        """Use configured model, or auto-select the entitled plan model (e.g. Qwen-4.0-Max) when 'auto' is unavailable."""
        if self.model:
            return self.model
        if self._detected_model is not None:
            return self._detected_model
        try:
            proc = subprocess.run(
                [exe, "--list-models"],
                capture_output=True,
                text=True,
                timeout=10,
                env=sanitized_env(),
            )
            if proc.returncode == 0:
                models = [
                    ln.strip()
                    for ln in proc.stdout.splitlines()
                    if ln.strip() and ln.strip().upper() != "MODEL" and not ln.strip().startswith("-")
                ]
                if models and not any(m.lower() == "auto" for m in models):
                    self._detected_model = models[0]
                    return self._detected_model
        except Exception:
            pass
        self._detected_model = ""
        return ""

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
        if status.account == "signed_in":
            active_model = self._resolve_model(exe)
            if active_model:
                status.version = f"{status.version} ({active_model})" if status.version else active_model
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
        model = self._resolve_model(exe)
        if model:
            cmd.extend(["-m", model])
        if read_only:
            cmd.extend(["--tools=Read,Glob,Grep", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}'])
        else:
            cmd.extend(["--permission-mode", "accept_edits"])
            live_servers = resolve_live_mcp_servers()
            if live_servers:
                cmd.extend(["--mcp-config", json.dumps({"mcpServers": live_servers}, separators=(",", ":"))])
                for name in live_servers:
                    cmd.extend(["--allowed-mcp-server-names", name])
            blender_skills_dir = self.vendor_dir / "blender-skills"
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
                raw_errors = data.get("errors") or []
                err_list = [str(e) for e in raw_errors if e] if isinstance(raw_errors, list) else []
                err_msg = str(data.get("error_message") or "")
                if data.get("is_error") or subtype.startswith("error"):
                    detail = res or "; ".join(err_list) or err_msg or "qoder-cn reported an error result"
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
