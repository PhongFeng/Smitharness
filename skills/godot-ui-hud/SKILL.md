---
name: godot-ui-hud
version: 1
description: Clean, accessible, responsive Godot 4 UI/HUD design using CanvasLayer, Theme tokens, and clear gameplay feedback.
---

# Godot 4 UI & HUD Design Skill

## When to Use
Use whenever creating or updating menus, HUD counters, objective prompts, pause/settings panels, victory/defeat screens, or Godot `.tres` UI themes.

## Standards
1. **Responsive Anchoring**: Use `Control` containers (`MarginContainer`, `HBoxContainer`, `VBoxContainer`, `CenterContainer`, `PanelContainer`) with proper anchors rather than hardcoded pixel coordinates so both 1280x720 and 1920x1080 render without clipping or overlap.
2. **Visual Hierarchy & Contrast**: Maintain high contrast between text and dark translucent panels (`>= 4.5:1`), clear typographic hierarchy (Title / HUD counter / Controls hint), and hover/focus states on every button.
3. **Complete Flow**: Ensure Start Menu -> Playing HUD -> Pause/Settings (volume slider, resume, restart) -> Victory/GameOver -> Replay works cleanly with mouse AND keyboard (`Enter`/`Space`/`Esc`).
4. **Verification Gate**: Run `smitharness-tool godot-verify --repo .` and inspect WebGL screenshots (`web_boot.png`, `web_gameplay.png`) for overlap or unreadable labels.
