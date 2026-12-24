from __future__ import annotations

import hashlib
import socket
import struct
import sys
from pathlib import Path
from typing import Any

import httpcore
from httpcore._backends.sync import SyncBackend, SyncStream
import httpx

# macOS BSD socket options for binding outbound TCP sockets to a specific interface (e.g. en1)
IP_BOUND_IF = 25
IPV6_BOUND_IF = 125


class BoundInterfaceBackend(SyncBackend):
    """SyncBackend that binds IP_BOUND_IF / IPV6_BOUND_IF *before* connect() on macOS."""

    def __init__(self, interface_name: str) -> None:
        self.interface_name = interface_name

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Any = None,
    ) -> httpcore.NetworkStream:
        if not self.interface_name or sys.platform != "darwin":
            return super().connect_tcp(
                host,
                port,
                timeout=timeout,
                local_address=local_address,
                socket_options=socket_options,
            )

        idx = socket.if_nametoindex(self.interface_name)
        packed = struct.pack("I", idx)
        last_err: OSError | None = None
        for af, socktype, proto, _, sa in socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM):
            sock = socket.socket(af, socktype, proto)
            try:
                if timeout is not None:
                    sock.settimeout(timeout)
                if af == socket.AF_INET:
                    sock.setsockopt(socket.IPPROTO_IP, IP_BOUND_IF, packed)
                elif af == socket.AF_INET6:
                    sock.setsockopt(socket.IPPROTO_IPV6, IPV6_BOUND_IF, packed)
                if local_address:
                    sock.bind((local_address, 0))
                if socket_options:
                    for opt in socket_options:
                        sock.setsockopt(*opt)
                sock.connect(sa)
                return SyncStream(sock)
            except OSError as exc:
                last_err = exc
                sock.close()
        raise httpcore.ConnectError(last_err or OSError(f"failed connecting to {host}:{port} via {self.interface_name}"))


class BoundInterfaceTransport(httpx.HTTPTransport):
    """HTTPTransport wiring BoundInterfaceBackend into httpcore ConnectionPool."""

    def __init__(self, interface_name: str = "", **kwargs: Any) -> None:
        super().__init__(**kwargs)
        if interface_name and sys.platform == "darwin":
            self._pool._network_backend = BoundInterfaceBackend(interface_name)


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
