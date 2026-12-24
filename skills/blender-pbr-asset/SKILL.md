---
name: blender-pbr-asset
version: 1
description: Reproducible headless Blender 4.5 LTS Python (bpy) pipeline for 3D modeling, UV unwrapping, PBR Metallic-Roughness materials, skeletal/keyframe animations, and GLB export for Godot 4.
---

# Blender 4.5 LTS 3D PBR & Animation Skill

## When to Use
Use whenever creating or refining 3D models, props, characters, environments, PBR materials, or animations.

## Pipeline Steps
1. **Reproducible Python Generator**: Write a standalone script `art/blender/<asset_name>.py` executed headlessly via:
   ```bash
   /Applications/Blender.app/Contents/MacOS/Blender --background --factory-startup --python art/blender/<asset_name>.py
   ```
2. **Clean Geometry & Scale**:
   - Start with `bpy.ops.wm.read_factory_settings(use_empty=True)`.
   - Real-world scale (1 Blender unit = 1 meter), object resting cleanly on `Z=0` with origin at base or logical pivot, apply transforms (`bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)`).
   - Keep triangle count <= 12,000 for hero characters and <= 5,000 for props (hard gate: 25,000).
3. **Mandatory UV Unwrap & PBR Materials**:
   - Every mesh MUST have a valid UV map (`TEXCOORD_0`), e.g. Smart UV Project (`bpy.ops.uv.smart_project()`).
   - Every material MUST use `ShaderNodeBsdfPrincipled` (`use_nodes = True`) with intentional Base Color, Metallic, Roughness (and optional Emission/Normal detail) so glTF exports valid `pbrMetallicRoughness`.
4. **Animations (when applicable)**:
   - Keyframe cleanly at 24/30 fps (`obj.keyframe_insert(...)` or armature pose bones), assign explicit Action names (`Idle`, `Walk`, `Spin`), and push to NLA tracks so Godot imports named `AnimationPlayer` clips.
5. **Export `.glb` for Godot**:
   - Export with `bpy.ops.export_scene.gltf(filepath=..., export_format='GLB', export_yup=True, export_apply=True, export_animations=True, export_materials='EXPORT')` to `art/exports/<asset_name>.glb`, and copy to `game/assets/models/<asset_name>.glb`.
   - Record asset metadata (polycount, animations, script path, status) in `art/manifest.yaml`.
6. **Mandatory Verification Gate**:
   ```bash
   smitharness-tool blender-verify --repo . --glb art/exports/<asset_name>.glb
   ```
   Confirm `passed: true`, non-zero bounding box, UV + PBR present, and 4-angle preview generated in `art/previews/<asset_name>.png`.
