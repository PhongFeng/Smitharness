# 3D Art Bible — __GAME_NAME__

## Visual Direction
- Stylized PBR 3D readable cleanly in WebGL 2.0 (`gl_compatibility`): crisp silhouettes, purposeful color contrast, grounded contact shadows.

## Technical Budgets (Blender -> Godot `.glb`)
- Hero character / interactive focal object: <= 12,000 triangles
- Props / modular environment pieces: <= 5,000 triangles each
- Required channels: `TEXCOORD_0` UV map + `pbrMetallicRoughness` (BaseColor, Roughness, Metallic, optional Emission)
- Scale convention: 1 Blender unit = 1 meter = 1 Godot unit; Y-up forward `-Z` on glTF export (`export_yup=True`).
- Every exported `.glb` must include a rendered 4-angle turntable PNG under `art/previews/`.
