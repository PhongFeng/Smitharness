from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from .base import AgentRunResult, AgentStatus, EventCallback, run_streaming_cli, sanitized_env


class AntigravityAdapter:
    """First-class adapter for Google Antigravity CLI (agy --input-format stream-json --output-format stream-json)."""

    agent_id = "antigravity"
    display_name = "Antigravity"

    def __init__(self, command: str) -> None:
        self.command = command

    def _resolve_cmd(self) -> str | None:
        if self.command:
            expanded = Path(os.path.expanduser(self.command))
            if expanded.exists():
                return str(expanded)
        for name in (self.command, "agy"):
            if name:
                found = shutil.which(name)
                if found:
                    return found
        fallback = Path.home() / ".local" / "bin" / "agy"
        if fallback.exists():
            return str(fallback)
        return None

    def _has_gemini_api_key_mode(self, env: dict[str, str]) -> bool:
        if not env.get("GEMINI_API_KEY", "").strip():
            return False
        settings_path = Path.home() / ".gemini" / "antigravity-cli" / "settings.json"
        if not settings_path.exists():
            return False
        try:
            cfg = json.loads(settings_path.read_text(encoding="utf-8"))
            return str(cfg.get("modelProvider") or "").strip().lower() == "gemini"
        except Exception:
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
            login = subprocess.run([exe, "login", "--status"], capture_output=True, text=True, timeout=10, env=env)
            if login.returncode == 0:
                status.account = "signed_in"
            elif self._has_gemini_api_key_mode(env):
                status.account = "api_key"
            else:
                status.account = "auth_required"
        except Exception:
            if self._has_gemini_api_key_mode(env):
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
            return AgentRunResult(exit_code=127, final_text="", duration_ms=0, errors=["agy CLI not found"])

        cmd = [
            exe,
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--disable-slash-commands",
            "--no-server",
        ]
        if read_only:
            ro_settings = json.dumps(
                {
                    "agentMode": "",
                    "toolPermission": "request-review",
                    "artifactReviewPolicy": "always-proceed",
                    "permissions": {
                        "deny": ["write_file(*)", "command(*)", "mcp(*)", "execute_url(*)"],
                    },
                },
                separators=(",", ":"),
            )
            cmd.extend(["--settings", ro_settings])
        else:
            rw_settings = json.dumps({"artifactReviewPolicy": "always-proceed"}, separators=(",", ":"))
            cmd.extend(["--dangerously-skip-permissions", "--settings", rw_settings])

        stdin_payload = json.dumps({"event": "user", "message": {"content": prompt}}, ensure_ascii=False) + "\n"

        messages: list[str] = []
        step_buffers: dict[int, list[str]] = {}
        final_result = ""
        errors: list[str] = []
        tool_calls = 0

        def _parse(line: str) -> None:
            nonlocal final_result, tool_calls
            try:
                data: dict[str, Any] = json.loads(line)
            except json.JSONDecodeError:
                return
            ev = data.get("event")
            if ev == "step_update":
                su = data.get("step_update") or {}
                step_type = str(su.get("step_type") or "")
                state = str(su.get("state") or "").upper()
                idx = int(su.get("step_index") or 0)

                if step_type == "agent_response":
                    delta = str(su.get("text_delta") or "")
                    if delta:
                        step_buffers.setdefault(idx, []).append(delta)
                    if state == "DONE":
                        text = "".join(step_buffers.pop(idx, [])).strip()
                        if text:
                            messages.append(text)
                            if emit:
                                emit("agent", text)
                elif step_type == "tool" and state == "DONE":
                    tool_calls += 1
                    tinfo = su.get("tool_info") or {}
                    tname = str(tinfo.get("name") or su.get("tool_name") or "tool")
                    terr = tinfo.get("error")
                    if terr:
                        err_msg = terr.get("message") if isinstance(terr, dict) else str(terr)
                        if emit:
                            emit("error", f"{tname} failed: {err_msg}")
                    elif emit:
                        params = tinfo.get("parameters") if isinstance(tinfo.get("parameters"), dict) else {}
                        target = (
                            params.get("CommandLine")
                            or params.get("Path")
                            or params.get("TargetFile")
                            or params.get("DirectoryPath")
                            or ""
                        )
                        detail = f"{tname}: {target}" if target else tname
                        emit("tool", str(detail)[:240])
            elif ev == "result":
                res = data.get("result") or {}
                status = str(res.get("status") or "").upper()
                resp = str(res.get("response") or "")
                err = str(res.get("error") or "")
                if (status and status != "SUCCESS") or err:
                    msg = err or f"antigravity ended with status {status or 'ERROR'}"
                    errors.append(msg)
                    if emit:
                        emit("error", msg)
                else:
                    final_result = resp
                    if emit and resp:
                        emit("result", resp)

        t0 = time.monotonic()
        rc = run_streaming_cli(
            cmd,
            cwd=cwd,
            stdin_text=stdin_payload,
            timeout_sec=timeout_sec,
            parse_stdout_line=_parse,
            emit=emit,
        )
        duration_ms = int((time.monotonic() - t0) * 1000)
        for leftover in step_buffers.values():
            txt = "".join(leftover).strip()
            if txt:
                messages.append(txt)
        final_text = final_result.strip() or (messages[-1] if messages else "")
        if rc == 0 and errors:
            rc = 1
        return AgentRunResult(
            exit_code=rc,
            final_text=final_text,
            duration_ms=duration_ms,
            tool_calls=tool_calls,
            errors=errors,
        )
