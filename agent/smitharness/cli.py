from __future__ import annotations

import argparse
import json
import sys

from smitharness.client import ControlPlaneClient
from smitharness.config import AgentConfig
from smitharness.gitops.repo import bootstrap_game_repo
from smitharness.kernel.loop import SmitharnessAgent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="smitharness-agent", description="Smitharness v2 Multi-Engine Game Development Agent")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_chk = sub.add_parser(
        "check",
        help="Probe Codex, Qoder CN, Antigravity, Claude Code, Godot 4, Smitharness Engine, Unreal 5.9, Blender 5.3, Chrome, and GitHub readiness",
    )
    p_chk.add_argument("--config", required=True)
    p_chk.add_argument("--ping", action="store_true", help="Also run a live read-only PONG connectivity check per subagent")
    p_chk.add_argument("--ping-timeout", type=int, default=60, help="Per-agent timeout in seconds for --ping")

    p_run = sub.add_parser("run", help="Run the Smitharness Agent daemon connected to control plane")
    p_run.add_argument("--config", required=True)

    p_init = sub.add_parser("init-game", help="Locally bootstrap a new multi-engine game repository")
    p_init.add_argument("--config", required=True)
    p_init.add_argument("--slug", required=True)
    p_init.add_argument("--name", required=True)
    p_init.add_argument("--engine", default="godot", choices=["godot", "smitharness", "unreal"])
    p_init.add_argument("--space", default="3d", choices=["2d", "3d", "2.5d"])
    p_init.add_argument("--repo-url", default="")
    p_init.add_argument("--auto-create", action="store_true")

    args = parser.parse_args(argv)
    cfg = AgentConfig.load(args.config)

    if args.cmd == "check":
        agent = SmitharnessAgent(cfg)
        caps = agent.probe_capabilities()
        if args.ping:
            caps["connectivity"] = agent.ping_agents(timeout_sec=args.ping_timeout)
        print(json.dumps(caps, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "init-game":
        repo_dir, url, sha = bootstrap_game_repo(
            cfg,
            slug=args.slug,
            name=args.name,
            description=f"{args.name} — {args.engine} Game",
            repo_url=args.repo_url,
            auto_create_repo=args.auto_create,
            engine=args.engine,
            engine_config={"space": args.space} if args.engine == "smitharness" else None,
        )
        print(json.dumps({"repo_dir": str(repo_dir), "repo_url": url, "head_sha": sha, "engine": args.engine}, indent=2))
        return 0

    if args.cmd == "run":
        token = cfg.read_node_token()
        client = ControlPlaneClient(cfg.server_url, token, server_interface=cfg.server_interface)
        agent = SmitharnessAgent(cfg, client=client)
        try:
            agent.run_forever()
        finally:
            client.close()
        return 0

    return 2


if __name__ == "__main__":
    sys.exit(main())
