# Smitharness Repository Agent Rules

## Engineering Principles
- Keep the Smitharness Agent kernel minimal, transparent, and traceable (`Observe -> Plan -> Act/Delegate -> Verify -> Reflect`).
- Deterministic work belongs in Harness tools (Git merge queue, Blender PBR validation, audio LUFS checks, Godot headless checks & Web export, Chrome WebGL verification), never in fragile prompt promises.
- First-class subagents are strictly **Codex CLI (`codex`)** and **Qoder CN CLI (`qoder-cn`)**. Every harness tool and skill must work equally for both.
- Never hardcode game-specific business roles into generic state machines; use explicit `TaskKind`, `Discipline`, and pure-function transition tables.
- Keep server RAM usage minimal (`server/` runs on a shared 1.6 GiB VPS alongside PostgreSQL and Nginx).
- Always verify changes with `go test ./...`, `pytest`, and `pnpm typecheck && pnpm build`.
