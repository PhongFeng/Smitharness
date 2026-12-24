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
4. **Live WebGL Browser Gate**: `smitharness-tool web-qa --repo .` (Web export <= 35 MB, Chrome WebGL boots with zero console/page errors, canvas non-blank, interactive screenshots captured).
5. **Actionable Defect Reporting**: Every defect must cite concrete evidence (file path, error line, screenshot, metric) and identify the responsible discipline (`blender_3d`, `audio`, `ui`, `godot_dev`).
