---
name: godot-3d-qa
version: 1
description: Quantitative Godot 3D WebGL QA verification combining headless tests, PBR asset checks, audio DSP checks, and Chrome WebGL screenshot inspection.
---

# Godot 3D WebGL QA Skill

## When to Use
Use during milestone verification, regression auditing, or investigating playtest bugs.

## Evidence-Based QA Protocol (Never Trust Self-Claims)
1. **Godot Headless Gate**: `smitharness-tool godot-verify --repo .` (zero script/import errors, all test cases passed).
2. **3D PBR Gate**: `smitharness-tool blender-verify --repo .` (every `.glb` within polycount budget, has UV + PBR material, has 4-angle preview).
3. **Audio Gate**: `smitharness-tool audio-verify --repo .` (zero clipping, non-silent, valid sample rate).
4. **Live WebGL Browser Gate**: `smitharness-tool web-qa --repo . --out /tmp/web-qa` (Web export <= 35 MB, Chrome WebGL boots with zero console/page errors, canvas non-blank, interactive screenshots captured; never commit `game/build/` wasm/pck artifacts to Git).
   - **Data-Driven Multi-Stage QA Script (`.smitharness/qa_script.json`)**: When present, `verify_web_build` automatically executes your scripted inputs and verifies frame pixel delta (`diff_from`):
     ```json
     {
       "boot_wait_ms": 4000,
       "steps": [
         {"action": "screenshot", "name": "title"},
         {"action": "click_rel", "x": 0.5, "y": 0.65},
         {"action": "wait", "ms": 1200},
         {"action": "key_tap", "key": "Space", "hold_ms": 120, "repeat": 2, "gap_ms": 250},
         {"action": "key_hold", "keys": ["KeyW", "KeyD"], "ms": 600},
         {"action": "screenshot", "name": "gameplay", "diff_from": "title", "min_diff": 1.0}
       ]
     }
     ```
5. **Actionable Defect Reporting**: Every defect must cite concrete evidence (file path, error line, screenshot, metric) and identify the responsible discipline (`blender_3d`, `audio`, `ui`, `godot_dev`).
