# Technical Architecture — Godot 4 3D Web

- Renderer: `gl_compatibility` (WebGL 2.0 single-threaded export for maximum browser compatibility without COOP/COEP issues).
- Autoloads:
  - `GameState` (`res://scripts/game_state.gd`): score, phase state (`MENU | PLAYING | PAUSED | WON`), JSON save/load at `user://save.json`.
  - `AudioManager` (`res://scripts/audio_manager.gd`): Master / SFX / BGM bus volume controls and one-shot SFX playback helper.
- Main Scene: `res://scenes/main.tscn` containing 3D `WorldEnvironment`, `DirectionalLight3D`, `Camera3D`, `Player` (`CharacterBody3D`), and `CanvasLayer` UI (Start Menu, HUD, Pause, Win overlay).
- Verification: `res://tests/run_tests.gd` runs headlessly via `Godot --headless --script res://tests/run_tests.gd`.
