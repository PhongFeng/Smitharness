# __GAME_NAME__ — Agent Operating Rules

- Engine: Godot 4 (Compatibility / WebGL 2.0 renderer — `gl_compatibility`).
- 3D Art: Generate reproducible Blender 5.3 Python scripts under `art/blender/`, export `.glb` with UVs, PBR Metallic-Roughness materials (and armature/animations when rigged) to `art/exports/` and copy into `game/assets/models/`, and update `art/manifest.yaml`.
- Audio: Prefer local AI multimodal synthesis via `smitharness-media audio-music` (`ACE-Step 1.5` looping `.ogg` BGM) and `smitharness-media audio-sfx` (`TangoFlux 515M` Foley `.wav` SFX), falling back to reproducible Python DSP scripts under `audio/scripts/` when local AI engines are unavailable; export to `audio/exports/` and mirror byte-identically to `game/assets/audio/` (peak < -1.0 dBFS, RMS in [-26, -12] dBFS) and update `audio/manifest.yaml`.
- UI: Keep menus/HUD responsive across 1280x720 and 1920x1080 with crisp contrast and keyboard+mouse focus.
- Do NOT run `git push` or switch branches — Smitharness Merge Queue merges and pushes after automated Harness verification passes.
