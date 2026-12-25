---
name: godot-3d-architecture
version: 1
description: Godot 4 3D WebGL-first game architecture, scene organization, Compatibility renderer rules, and automated headless tests.
---

# Godot 4 3D Web Architecture Skill

## When to Use
Use whenever designing or implementing 3D gameplay scenes, GDScript controllers, lighting, camera rigs, save/load, or test cases in `game/`.

## Non-Negotiable Rules
1. **WebGL 2.0 Compatibility Renderer**: Always keep `rendering/renderer/rendering_method="gl_compatibility"`. Never use Forward+-only features (SDFGI, VoxelGI, volumetric fog, compute shaders). Use `DirectionalLight3D`, `OmniLight3D`, `WorldEnvironment` with `ProceduralSkyMaterial`, `StandardMaterial3D` PBR, and simple WebGL 2.0 compatible `ShaderMaterial` (e.g., vertex waves + fresnel water).
2. **Single-Threaded Web Export & Crackle-Free Web Audio**: Keep `variant/thread_support=false` in `game/export_presets.cfg` so exported builds run immediately in any browser without COOP/COEP failures. Because single-threaded WebGL shares the main JS thread, ALWAYS configure `[audio] general/default_playback_type.web=1` (`Sample`) and `driver/output_latency.web=60` in `game/project.godot` and NEVER override `AudioStreamPlayer.playback_type = AudioServer.PLAYBACK_TYPE_STREAM` on Web.
3. **Importing Blender `.glb` Models**: Place exported `.glb` files in both `art/exports/` and `game/assets/models/` (byte-identical — enforced by Harness gate). Instantiate them cleanly inside Godot 3D scenes (`load("res://assets/models/<name>.glb").instantiate()` or scene ext_resource) and verify scale/orientation (`Y-up`, `-Z forward`).
4. **Automated Tests & Multi-Stage Web QA**: Every gameplay feature added must extend `game/tests/run_tests.gd` with deterministic assertions. For multi-stage games, maintain `.smitharness/qa_script.json` so Chrome WebGL QA exercises real user inputs, captures per-stage screenshots, and verifies frame pixel delta (`diff_from`).
5. **Verification Gate**: Before finishing, run:
   ```bash
   smitharness-tool godot-verify --repo .
   ```
   Ensure zero `SCRIPT ERROR` / `Parse Error` lines and `"passed": true`.
