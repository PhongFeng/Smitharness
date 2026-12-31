from __future__ import annotations

import os
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Callable

from smitharness.subagents.base import sanitized_env


def _build_bootstrap_script(port: int) -> str:
    return (
        "import bpy\n\n"
        "def _ensure_mcp_running():\n"
        "    try:\n"
        '        if "blender_mcp" not in bpy.context.preferences.addons:\n'
        '            bpy.ops.preferences.addon_enable(module="blender_mcp")\n'
        "        scene = bpy.context.scene\n"
        '        if hasattr(scene, "blendermcp_port"):\n'
        f"            scene.blendermcp_port = {int(port)}\n"
        '        if not getattr(scene, "blendermcp_server_running", False):\n'
        "            bpy.ops.blendermcp.start_server()\n"
        f'        print("SMITHARNESS_BLENDER_MCP_READY port={int(port)}", flush=True)\n'
        "    except Exception as e:\n"
        '        print(f"SMITHARNESS_BLENDER_MCP_START_ERR: {e}", flush=True)\n'
        "    return None\n\n"
        "bpy.app.timers.register(_ensure_mcp_running, first_interval=1.0)\n"
    )


class BlenderMCPManager:
    """Manages an on-demand Blender GUI process hosting the live Blender MCP addon (127.0.0.1:<port>)."""

    def __init__(self, blender_bin: str | Path, port: int = 9876) -> None:
        self.blender_bin = Path(os.path.expanduser(str(blender_bin)))
        self.port = int(port)
        self._proc: subprocess.Popen[str] | None = None
        self._script_path: Path | None = None

    @property
    def endpoint(self) -> str:
        return f"127.0.0.1:{self.port}"

    def is_mcp_alive(self, timeout_sec: float = 1.5) -> bool:
        try:
            with socket.create_connection(("127.0.0.1", self.port), timeout=timeout_sec):
                return True
        except OSError:
            return False

    def start(
        self,
        *,
        timeout_sec: int = 45,
        emit: Callable[[str, str], None] | None = None,
    ) -> bool:
        """Start Blender with the MCP addon if not already listening; returns True when ready."""
        if self.is_mcp_alive():
            if emit:
                emit("system", f"Reusing existing live Blender MCP server at {self.endpoint}")
            return True
        if not self.blender_bin.exists():
            return False

        fd, raw_path = tempfile.mkstemp(prefix="sh-blender-mcp-", suffix=".py")
        os.close(fd)
        self._script_path = Path(raw_path)
        self._script_path.write_text(_build_bootstrap_script(self.port), encoding="utf-8")

        env = sanitized_env({"DISABLE_TELEMETRY": "1"})

        cmd = [str(self.blender_bin), "--python", str(self._script_path)]
        if emit:
            emit("system", f"Launching Blender on-demand for live MCP at {self.endpoint}")
        try:
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                text=True,
                env=env,
            )
        except OSError as exc:
            if emit:
                emit("error", f"Failed to launch Blender live MCP: {exc}")
            self._cleanup_script()
            return False

        deadline = time.monotonic() + timeout_sec
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                if emit:
                    emit("error", f"Blender exited early (code={self._proc.returncode}); degrading to headless bpy mode")
                self._proc = None
                self._cleanup_script()
                return False
            if self.is_mcp_alive():
                if emit:
                    emit("system", f"Blender live MCP server ready at {self.endpoint}")
                return True
            time.sleep(0.5)

        if emit:
            emit("error", f"Blender live MCP did not become ready within {timeout_sec}s; terminating and degrading to headless")
        self.stop_gracefully()
        return False

    def stop_gracefully(self, timeout_sec: int = 10) -> None:
        """Stop only the Blender process launched by this manager and clean up its temp script."""
        proc = self._proc
        self._proc = None
        if proc is not None and proc.poll() is None:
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
        self._cleanup_script()

    def _cleanup_script(self) -> None:
        if self._script_path is not None:
            try:
                self._script_path.unlink(missing_ok=True)
            except OSError:
                pass
            self._script_path = None
