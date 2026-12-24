from __future__ import annotations

import hashlib
import socket
import struct
import sys
from pathlib import Path
from typing import Any

import httpcore
import httpx

# macOS BSD socket options for binding outbound TCP sockets to a specific interface (e.g. en1)
IP_BOUND_IF = 25
IPV6_BOUND_IF = 125


def _macos_socket_options(interface_name: str) -> list[tuple[int, int, bytes]]:
    if not interface_name or sys.platform != "darwin":
        return []
    idx = socket.if_nametoindex(interface_name)
    packed = struct.pack("I", idx)
    # Apply IP_BOUND_IF for IPv4; httpcore passes these to socket.setsockopt
    return [(socket.IPPROTO_IP, IP_BOUND_IF, packed)]


class BoundInterfaceTransport(httpx.HTTPTransport):
    """HTTPTransport supporting macOS IP_BOUND_IF binding (immune to system VPN routing issues)."""

    def __init__(self, interface_name: str = "", **kwargs: Any) -> None:
        self._interface_name = interface_name
        socket_opts = _macos_socket_options(interface_name) if interface_name else None
        if socket_opts:
            kwargs["socket_options"] = socket_opts
        super().__init__(**kwargs)


class ControlPlaneClient:
    """Typed HTTPS client between the mac-mini Smitharness Agent and the Go control plane."""

    def __init__(self, server_url: str, token: str, server_interface: str = "") -> None:
        self.base_url = server_url.rstrip("/")
        headers = {"Authorization": f"Bearer {token}"}
        transport = BoundInterfaceTransport(interface_name=server_interface) if server_interface else None
        # When server_interface is explicitly set, ignore proxy env vars just like Go's --noproxy path.
        trust_env = not bool(server_interface)
        self._client = httpx.Client(
            base_url=self.base_url,
            headers=headers,
            timeout=httpx.Timeout(30.0, read=60.0, write=120.0),
            transport=transport,
            trust_env=trust_env,
        )

    def close(self) -> None:
        self._client.close()

    def heartbeat(self, capabilities: dict[str, Any], active_run_id: str = "") -> dict[str, Any]:
        resp = self._client.post(
            "/api/v1/node/heartbeat",
            json={"capabilities": capabilities, "active_run_id": active_run_id},
        )
        resp.raise_for_status()
        return resp.json()

    def claim(self) -> dict[str, Any] | None:
        resp = self._client.post("/api/v1/node/claim", json={})
        if resp.status_code == 204:
            return None
        resp.raise_for_status()
        return resp.json()

    def emit_event(self, run_id: str, kind: str, message: str, data: dict[str, Any] | None = None) -> None:
        try:
            self._client.post(
                f"/api/v1/node/runs/{run_id}/events",
                json={"kind": kind, "message": message[:16000], "data": data or {}},
                timeout=10.0,
            )
        except Exception:
            pass

    def upload_artifact(
        self,
        run_id: str,
        project_id: str,
        kind: str,
        file_path: Path,
        media_type: str = "application/octet-stream",
    ) -> dict[str, Any]:
        data = file_path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        resp = self._client.post(
            f"/api/v1/node/runs/{run_id}/artifacts",
            params={
                "project_id": project_id,
                "kind": kind,
                "filename": file_path.name,
                "media_type": media_type,
                "sha256": sha,
            },
            content=data,
            headers={"Content-Type": media_type},
            timeout=180.0,
        )
        resp.raise_for_status()
        return resp.json()

    def complete_run(self, run_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        resp = self._client.post(f"/api/v1/node/runs/{run_id}/complete", json=payload, timeout=60.0)
        resp.raise_for_status()
        return resp.json()

    def list_proposals(self, project_id: str = "") -> list[dict[str, Any]]:
        resp = self._client.get("/api/v1/node/evolution/proposals", params={"project_id": project_id})
        resp.raise_for_status()
        return resp.json().get("proposals", [])
