# Release Readiness Criteria (RRC) — Godot 3D Web

| Dimension | Gate |
| --- | --- |
| Gameplay | Playable start-to-goal/win/restart loop with clear objective HUD and zero softlocks |
| Systems | Main Menu, Pause, Volume Settings, local Save/Load (`user://`) |
| 3D PBR Art | All custom `.glb` assets pass triangle/UV/PBR checks with 4-angle turntable previews |
| Audio | Procedural SFX & ambience pass zero-clipping & non-silence DSP checks |
| WebGL Build | Godot headless import & tests pass, Web export <= 35 MB, Chrome WebGL boots with 0 errors and non-blank canvas |
