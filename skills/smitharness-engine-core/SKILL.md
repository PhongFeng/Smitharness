---
name: smitharness-engine-core
version: 1
description: Smitharness Engine (@smitharness/engine) unified 2D/3D/2.5D AI-native architecture, OFPA JSON specs, strict TypeScript ECS systems, and deterministic physics.
---

# Smitharness Engine Core Architecture Skill

## When to Use
Use whenever designing or implementing gameplay worlds, prefabs, physics, asset manifests, or TypeScript ECS systems inside a Smitharness Engine repository (`game/engine.config.json`).

## Non-Negotiable Rules
1. **Narrow Engine Surface Only**: NEVER import `three` or `@dimforge/rapier*` directly in `game/src/`. Import exclusively from `@smitharness/engine`, `@smitharness/engine/core`, `@smitharness/engine/runtime`, and `@smitharness/engine/test`.
2. **OFPA Pure-Text Organization**: Keep each entity template in its own `game/prefabs/<id>.prefab.json`, each level/area in `game/worlds/<id>.world.json`, and every asset registered in `game/assets.manifest.json` so parallel worktrees never collide.
3. **Unified 2D / 3D / 2.5D Conventions**:
   - In `2d` mode, prefer `transform2d` (`x, y, rotDeg, sx, sy, layer, zOrder`), `sprite` / `spriteAnimator` / `tilemap` / `shape2d`, and `box2d` / `circle2d` colliders.
   - In `3d` mode, use `transform` (Y-up, meters), `mesh` (direct `.glb` PBR) or `primitive3d`, and `box` / `sphere` / `capsule` colliders aligned closely to model bounding heights.
   - In `2.5d` mode, combine 3D world geometry with `billboard: true` 2D sprites cleanly.
4. **Determinism & Zero-NaN Discipline**: Use `world.rng` (never `Math.random()`) inside gameplay systems and never mutate transforms with non-finite numbers. Always expose key gameplay telemetry via `world.gameState` and `entity.state` so Semantic Inspector assertions work deterministically.
5. **Verification Gate**: Before finishing, run:
   ```bash
   smitharness-tool engine-verify --repo .
   ```
   Ensure zero Schema/TypeScript/Asset-Linker errors and `"passed": true`.
