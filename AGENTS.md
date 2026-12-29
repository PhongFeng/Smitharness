# Smitharness Repository Agent Rules

## Engineering Principles
- Keep the Smitharness Agent kernel minimal, transparent, and traceable (`Observe -> Plan -> Act/Delegate -> Verify -> Reflect`).
- Deterministic work belongs in Harness tools (Git merge queue, Blender PBR validation, audio LUFS checks, engine headless checks & Web export for Godot / Smitharness Engine / Unreal, Chrome WebGL/Semantic QA verification), never in fragile prompt promises.
- First-class subagents are **Codex CLI (`codex`)**, **Qoder CN CLI (`qoder-cn`)**, **Antigravity CLI (`antigravity` / `agy`)**, and **Claude Code CLI (`claude-code` / `claude`)**. Every harness tool and skill must work equally for all of them.
- Never hardcode game-specific business roles into generic state machines; use explicit `TaskKind`, `Discipline`, `EngineID`, and pure-function transition tables.
- Keep server RAM usage minimal (`server/` runs on a shared 1.6 GiB VPS alongside PostgreSQL and Nginx).
- Always verify changes with `go test ./...`, `pytest`, `engine` (`pnpm typecheck && pnpm test && pnpm build`), and `console` (`pnpm typecheck && pnpm build`).
