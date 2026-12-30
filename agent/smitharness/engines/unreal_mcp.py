from __future__ import annotations

import json
import os
import platform
import socket
import subprocess
import time
from pathlib import Path
from typing import Any, Callable


class UnrealMCPManager:
    """Manages an on-demand UE 5.9 Editor process hosting the official Unreal MCP server (127.0.0.1:<port>/mcp)."""

    def __init__(self, engine_root: Path, port: int = 8000, ddc_dir: Path | None = None) -> None:
        self.engine_root = engine_root
        self.port = port
        self.ddc_dir = ddc_dir
        self._proc: subprocess.Popen[str] | None = None

    @property
    def endpoint_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/mcp"

    def editor_gui_binary(self) -> Path:
        sys_name = platform.system().lower()
        if sys_name == "windows":
            return self.engine_root / "Engine" / "Binaries" / "Win64" / "UnrealEditor.exe"
        if sys_name == "darwin":
            return self.engine_root / "Engine" / "Binaries" / "Mac" / "UnrealEditor"
        return self.engine_root / "Engine" / "Binaries" / "Linux" / "UnrealEditor"

    def is_mcp_alive(self, timeout_sec: float = 1.5) -> bool:
        try:
            with socket.create_connection(("127.0.0.1", self.port), timeout=timeout_sec):
                return True
        except OSError:
            return False

    def client_mcp_config(self) -> dict[str, Any]:
        return {
            "mcpServers": {
                "unreal": {
                    "type": "http",
                    "url": self.endpoint_url,
                }
            }
        }

    def write_project_mcp_config(self, workspace_dir: Path) -> Path:
        """Write temporary project-local .mcp.json so all MCP-aware CLIs discover the live UE 5.9 MCP server."""
        mcp_file = workspace_dir / ".mcp.json"
        existing: dict[str, Any] = {}
        if mcp_file.exists():
            try:
                parsed = json.loads(mcp_file.read_text(encoding="utf-8"))
                if isinstance(parsed, dict):
                    existing = parsed
            except Exception:
                existing = {}
        servers = existing.setdefault("mcpServers", {})
        if isinstance(servers, dict):
            servers["unreal"] = {"type": "http", "url": self.endpoint_url}
        mcp_file.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")
        return mcp_file

    def start_for_project(
        self,
        uproject_path: Path,
        *,
        timeout_sec: int = 120,
        emit: Callable[[str, str], None] | None = None,
    ) -> bool:
        if self.is_mcp_alive():
            return True
        exe = self.editor_gui_binary()
        if not exe.exists() or not uproject_path.exists():
            return False

        env = dict(os.environ)
        if self.ddc_dir is not None:
            self.ddc_dir.mkdir(parents=True, exist_ok=True)
            env["UE-LocalDataCachePath"] = str(self.ddc_dir)

        cmd = [
            str(exe),
            str(uproject_path),
            "-NoSplash",
            "-NoSound",
            "-Unattended",
            "-NullRHI",
            "-notraceserver",
            "-ModelContextProtocolStartServer",
            f"-ModelContextProtocolPort={self.port}",
        ]
        if emit:
            emit("system", f"Launching Unreal Engine 5.9 Editor for live MCP at {self.endpoint_url}")
        try:
            self._proc = subprocess.Popen(
                cmd,
                cwd=str(uproject_path.parent),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                text=True,
                env=env,
            )
        except OSError as exc:
            if emit:
                emit("error", f"Failed to launch UE 5.9 Editor MCP: {exc}")
            return False

        deadline = time.monotonic() + timeout_sec
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                if emit:
                    emit("error", f"UE 5.9 Editor exited early (code={self._proc.returncode}); degrading to headless mode")
                self._proc = None
                return False
            if self.is_mcp_alive():
                if emit:
                    emit("system", f"Unreal Engine 5.9 MCP server ready at {self.endpoint_url}")
                return True
            time.sleep(1.5)

        if emit:
            emit("error", f"UE 5.9 MCP did not become ready within {timeout_sec}s; terminating and degrading to headless")
        self.stop_gracefully()
        return False

    def stop_gracefully(self, timeout_sec: int = 15) -> None:
        if self._proc is None:
            return
        proc = self._proc
        self._proc = None
        if proc.poll() is not None:
            return
        try:
            proc.terminate()
            proc.wait(timeout=timeout_sec)
        except subprocess.TimeoutExpired:
            proc.kill()
            try:
                proc.wait(timeout=5)
            except Exception:
                pass
        except Exception:
            pass
        for _ in range(15):
            if not self.is_mcp_alive(timeout_sec=0.2):
                break
            time.sleep(0.2)
