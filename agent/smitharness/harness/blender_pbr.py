from __future__ import annotations

import hashlib
import json
import struct
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from smitharness.subagents.base import sanitized_env


@dataclass
class GlbCheckResult:
    path: str
    passed: bool
    triangles: int = 0
    meshes: int = 0
    has_uv: bool = False
    has_pbr_material: bool = False
    has_skinning: bool = False
    animations: list[str] = field(default_factory=list)
    bbox_size: list[float] = field(default_factory=list)
    game_synced: bool | None = None
    issues: list[str] = field(default_factory=list)
    preview_png: str = ""
    animation_sheets: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "passed": self.passed,
            "triangles": self.triangles,
            "meshes": self.meshes,
            "has_uv": self.has_uv,
            "has_pbr_material": self.has_pbr_material,
            "has_skinning": self.has_skinning,
            "animations": self.animations,
            "bbox_size": self.bbox_size,
            "game_synced": self.game_synced,
            "issues": self.issues,
            "preview_png": self.preview_png,
            "animation_sheets": self.animation_sheets,
        }


def _parse_glb_json(glb_path: Path) -> dict[str, Any]:
    with glb_path.open("rb") as fh:
        header = fh.read(20)
        if len(header) < 20:
            raise ValueError("GLB file too small")
        magic, version, _length, chunk_len, chunk_type = struct.unpack("<4sIIII", header)
        if magic != b"glTF" or version != 2:
            raise ValueError(f"Not a valid glTF 2.0 GLB (magic={magic!r}, version={version})")
        if chunk_type != 0x4E4F534A:  # JSON
            raise ValueError("First GLB chunk is not JSON")
        raw_bytes = fh.read(chunk_len)
    if len(raw_bytes) < chunk_len:
        raise ValueError("Truncated GLB JSON chunk")
    return json.loads(raw_bytes.decode("utf-8"))


def verify_glb_file(glb_path: Path, max_triangles: int = 25000) -> GlbCheckResult:
    """Deterministically inspect a Blender-exported GLB for WebGL 3D PBR & polycount budgets."""
    issues: list[str] = []
    try:
        gltf = _parse_glb_json(glb_path)
    except Exception as exc:
        return GlbCheckResult(path=str(glb_path), passed=False, issues=[str(exc)])

    accessors = gltf.get("accessors") or []
    meshes = gltf.get("meshes") or []
    materials = gltf.get("materials") or []
    skins = gltf.get("skins") or []
    animations = [str(a.get("name") or f"anim_{i}") for i, a in enumerate(gltf.get("animations") or [])]

    total_tris = 0
    has_uv = False
    has_joints = False
    has_weights = False
    min_pt = [float("inf"), float("inf"), float("inf")]
    max_pt = [float("-inf"), float("-inf"), float("-inf")]

    for mesh in meshes:
        for prim in mesh.get("primitives") or []:
            attrs = prim.get("attributes") or {}
            if "TEXCOORD_0" in attrs:
                has_uv = True
            if "JOINTS_0" in attrs:
                has_joints = True
            if "WEIGHTS_0" in attrs:
                has_weights = True
            pos_idx = attrs.get("POSITION")
            if isinstance(pos_idx, int) and 0 <= pos_idx < len(accessors):
                acc = accessors[pos_idx]
                amin, amax = acc.get("min"), acc.get("max")
                if isinstance(amin, list) and len(amin) == 3 and isinstance(amax, list) and len(amax) == 3:
                    for axis in range(3):
                        min_pt[axis] = min(min_pt[axis], float(amin[axis]))
                        max_pt[axis] = max(max_pt[axis], float(amax[axis]))
            mode = prim.get("mode", 4)  # 4 = TRIANGLES, 5 = TRIANGLE_STRIP, 6 = TRIANGLE_FAN
            idx_acc = prim.get("indices")
            vert_count = 0
            if isinstance(idx_acc, int) and 0 <= idx_acc < len(accessors):
                vert_count = int(accessors[idx_acc].get("count", 0))
            elif isinstance(pos_idx, int) and 0 <= pos_idx < len(accessors):
                vert_count = int(accessors[pos_idx].get("count", 0))
            if mode == 4:
                total_tris += vert_count // 3
            elif mode in (5, 6):
                total_tris += max(0, vert_count - 2)

    has_pbr = any("pbrMetallicRoughness" in m for m in materials if isinstance(m, dict))
    has_skinning = bool(skins) and has_joints and has_weights
    bbox = [0.0, 0.0, 0.0]
    if all(x != float("inf") for x in min_pt):
        bbox = [round(max_pt[i] - min_pt[i], 4) for i in range(3)]

    if len(meshes) == 0:
        issues.append("GLB contains zero meshes")
    if total_tris == 0:
        issues.append("GLB has zero triangles")
    elif total_tris > max_triangles:
        issues.append(f"Triangle count {total_tris} exceeds WebGL budget {max_triangles}")
    if not has_uv:
        issues.append("Missing TEXCOORD_0 UV map on mesh primitives")
    if not has_pbr:
        issues.append("Missing PBR Metallic-Roughness material")
    if skins and not (has_joints and has_weights):
        issues.append("Rigged GLB declares skins but lacks JOINTS_0/WEIGHTS_0 (export with export_apply=False)")
    if max(bbox) <= 0.0:
        issues.append("Degenerate zero-size bounding box")

    return GlbCheckResult(
        path=str(glb_path),
        passed=len(issues) == 0,
        triangles=total_tris,
        meshes=len(meshes),
        has_uv=has_uv,
        has_pbr_material=has_pbr,
        has_skinning=has_skinning,
        animations=animations,
        bbox_size=bbox,
        issues=issues,
    )


_TURNTABLE_BLENDER_PY = r"""
import bpy, math, sys, os
from mathutils import Vector

argv = sys.argv
args = argv[argv.index("--") + 1:]
glb_path, out_png = args[0], args[1]

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=glb_path)

meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
if not meshes:
    sys.exit(2)

# Compute combined world bounding box
coords = []
for obj in meshes:
    for v in obj.bound_box:
        coords.append(obj.matrix_world @ Vector(v))
min_v = Vector((min(c.x for c in coords), min(c.y for c in coords), min(c.z for c in coords)))
max_v = Vector((max(c.x for c in coords), max(c.y for c in coords), max(c.z for c in coords)))
center = (min_v + max_v) * 0.5
radius = max((max_v - min_v).length * 0.5, 0.25)

scene = bpy.context.scene
scene.render.engine = 'BLENDER_WORKBENCH'
scene.display.shading.light = 'STUDIO'
scene.display.shading.color_type = 'TEXTURE'
for _mat in bpy.data.materials:
    if _mat and _mat.node_tree:
        _bsdf = next((n for n in _mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        if _bsdf:
            _bc = _bsdf.inputs.get('Base Color')
            if _bc and _bc.is_linked:
                _src = _bc.links[0].from_node
                if _src.type == 'TEX_IMAGE':
                    _mat.node_tree.nodes.active = _src
            elif _bc:
                _mat.diffuse_color = tuple(_bc.default_value)
scene.render.resolution_x = 512
scene.render.resolution_y = 512
scene.render.film_transparent = False
if scene.world is None:
    scene.world = bpy.data.worlds.new("World")
scene.world.color = (0.06, 0.09, 0.14)

cam_data = bpy.data.cameras.new("Cam")
cam_obj = bpy.data.objects.new("Cam", cam_data)
scene.collection.objects.link(cam_obj)
scene.camera = cam_obj

dist = radius * 2.8
angles = [
    ("front", 0.0, 0.25),
    ("side", math.pi * 0.5, 0.25),
    ("back", math.pi, 0.25),
    ("iso", math.pi * 0.25, 0.55),
]
parts = []
base_dir = os.path.dirname(out_png)
os.makedirs(base_dir, exist_ok=True)
for tag, az, el in angles:
    pos = center + Vector((
        dist * math.cos(el) * math.sin(az),
        -dist * math.cos(el) * math.cos(az),
        dist * math.sin(el),
    ))
    cam_obj.location = pos
    direction = center - pos
    cam_obj.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()
    part_path = f"{out_png}.{tag}.png"
    scene.render.filepath = part_path
    bpy.ops.render.render(write_still=True)
    parts.append(part_path)
"""


def render_glb_turntable(blender_bin: str, glb_path: Path, out_png: Path, timeout_sec: int = 120) -> bool:
    """Render a 2x2 4-angle turntable preview PNG of a GLB asset using headless Blender + Pillow."""
    if not Path(blender_bin).exists() or not glb_path.exists():
        return False
    out_png.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as tf:
        tf.write(_TURNTABLE_BLENDER_PY)
        script_path = Path(tf.name)
    tiles = [Path(f"{out_png}.{tag}.png") for tag in ("front", "side", "back", "iso")]
    try:
        proc = subprocess.run(
            [blender_bin, "--background", "--factory-startup", "--python", str(script_path), "--", str(glb_path), str(out_png)],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            env=sanitized_env(),
        )
        if proc.returncode != 0:
            return False
        from PIL import Image

        if not all(t.exists() for t in tiles):
            return False
        sheet = Image.new("RGB", (1024, 1024), (15, 23, 36))
        positions = [(0, 0), (512, 0), (0, 512), (512, 512)]
        for tile, pos in zip(tiles, positions):
            with Image.open(tile) as img:
                sheet.paste(img.convert("RGB").resize((512, 512)), pos)
        sheet.save(out_png, format="PNG")
        return True
    except Exception:
        return False
    finally:
        for tile in tiles:
            tile.unlink(missing_ok=True)
        script_path.unlink(missing_ok=True)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_asset_budgets(repo_dir: Path, fallback_max: int) -> tuple[int, dict[str, int]]:
    budget_file = repo_dir / ".smitharness" / "asset_budgets.json"
    if not budget_file.exists():
        return fallback_max, {}
    try:
        raw = json.loads(budget_file.read_text(encoding="utf-8"))
        default_max = int(raw.get("default_max_triangles") or fallback_max)
        overrides = {str(k): int(v) for k, v in (raw.get("overrides") or {}).items()}
        return default_max, overrides
    except Exception:
        return fallback_max, {}


_ANIM_SHEET_BLENDER_PY = r"""
import bpy, json, math, os, re, sys
from mathutils import Vector

argv = sys.argv
args = argv[argv.index("--") + 1:]
glb_path, out_dir, glb_stem = args[0], args[1], args[2]

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=glb_path)

meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
armatures = [o for o in bpy.context.scene.objects if o.type == 'ARMATURE']
actions = list(bpy.data.actions)
if not meshes or not actions:
    print("ANIM_SHEETS_JSON:{}")
    sys.exit(0)

scene = bpy.context.scene
scene.render.engine = 'BLENDER_WORKBENCH'
scene.display.shading.light = 'STUDIO'
scene.display.shading.color_type = 'TEXTURE'
for _mat in bpy.data.materials:
    if _mat and _mat.node_tree:
        _bsdf = next((n for n in _mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        if _bsdf:
            _bc = _bsdf.inputs.get('Base Color')
            if _bc and _bc.is_linked:
                _src = _bc.links[0].from_node
                if _src.type == 'TEX_IMAGE':
                    _mat.node_tree.nodes.active = _src
            elif _bc:
                _mat.diffuse_color = tuple(_bc.default_value)
scene.render.resolution_x = 256
scene.render.resolution_y = 256
scene.render.film_transparent = False
if scene.world is None:
    scene.world = bpy.data.worlds.new("World")
scene.world.color = (0.07, 0.10, 0.16)

cam_data = bpy.data.cameras.new("AnimCam")
cam_obj = bpy.data.objects.new("AnimCam", cam_data)
scene.collection.objects.link(cam_obj)
scene.camera = cam_obj

def compute_bounds():
    depsgraph = bpy.context.evaluated_depsgraph_get()
    coords = []
    for obj in meshes:
        ev = obj.evaluated_get(depsgraph)
        for v in ev.bound_box:
            coords.append(ev.matrix_world @ Vector(v))
    if not coords:
        return Vector((0, 0, 0.9)), 1.0
    min_v = Vector((min(c.x for c in coords), min(c.y for c in coords), min(c.z for c in coords)))
    max_v = Vector((max(c.x for c in coords), max(c.y for c in coords), max(c.z for c in coords)))
    return (min_v + max_v) * 0.5, max((max_v - min_v).length * 0.5, 0.35)

os.makedirs(out_dir, exist_ok=True)
target_arm = armatures[0] if armatures else meshes[0]
if target_arm.animation_data is None:
    target_arm.animation_data_create()
# Mute NLA tracks so assigning action drives evaluation cleanly
for tr in list(target_arm.animation_data.nla_tracks):
    tr.mute = True

manifest = {}
for act in actions[:8]:
    f0, f1 = act.frame_range
    if f1 <= f0:
        f0, f1 = 1.0, 24.0
    target_arm.animation_data.action = act
    # Blender 5.x slotted actions support
    if hasattr(act, "slots") and len(act.slots) > 0 and hasattr(target_arm.animation_data, "action_slot"):
        try:
            target_arm.animation_data.action_slot = act.slots[0]
        except Exception:
            pass
    safe = re.sub(r"[^a-zA-Z0-9_-]+", "_", act.name).strip("_") or "clip"
    tiles = []
    # 8 phases: top row 3/4 view (az=0.65), bottom row crisp side view (az=1.57)
    for idx in range(8):
        phase = idx / 8.0
        frame = f0 + (f1 - f0) * phase
        scene.frame_set(int(round(frame)), subframe=frame - int(round(frame)))
        bpy.context.view_layer.update()
        center, radius = compute_bounds()
        dist = radius * 2.55
        az = math.pi * 0.22 if idx < 4 else math.pi * 0.50
        el = 0.20 if idx < 4 else 0.12
        pos = center + Vector((
            dist * math.cos(el) * math.sin(az),
            -dist * math.cos(el) * math.cos(az),
            dist * math.sin(el),
        ))
        cam_obj.location = pos
        cam_obj.rotation_euler = (center - pos).to_track_quat('-Z', 'Y').to_euler()
        tile_path = os.path.join(out_dir, f".{glb_stem}__{safe}_f{idx}.png")
        scene.render.filepath = tile_path
        bpy.ops.render.render(write_still=True)
        tiles.append(tile_path)
    manifest[act.name] = {"safe": safe, "tiles": tiles}

print("ANIM_SHEETS_JSON:" + json.dumps(manifest))
"""


def render_glb_animation_sheets(
    blender_bin: str,
    glb_path: Path,
    previews_dir: Path,
    timeout_sec: int = 180,
) -> dict[str, Path]:
    """Render 8-phase (4x2) animation contact sheet PNGs for every animation clip in a rigged GLB."""
    if not blender_bin or not Path(blender_bin).exists() or not glb_path.exists():
        return {}
    previews_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as tf:
        tf.write(_ANIM_SHEET_BLENDER_PY)
        script_path = Path(tf.name)
    out_map: dict[str, Path] = {}
    try:
        proc = subprocess.run(
            [
                blender_bin,
                "--background",
                "--factory-startup",
                "--python",
                str(script_path),
                "--",
                str(glb_path),
                str(previews_dir),
                glb_path.stem,
            ],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            env=sanitized_env(),
        )
        if proc.returncode != 0:
            return {}
        raw_manifest: dict[str, Any] = {}
        for line in proc.stdout.splitlines():
            if line.startswith("ANIM_SHEETS_JSON:"):
                raw_manifest = json.loads(line.split("ANIM_SHEETS_JSON:", 1)[1].strip())
                break
        if not raw_manifest:
            return {}

        from PIL import Image, ImageDraw

        for clip_name, meta in raw_manifest.items():
            tiles = [Path(p) for p in meta.get("tiles") or []]
            if len(tiles) != 8 or not all(t.exists() for t in tiles):
                for t in tiles:
                    t.unlink(missing_ok=True)
                continue
            sheet = Image.new("RGB", (1024, 512), (18, 25, 40))
            draw = ImageDraw.Draw(sheet)
            for idx, tile in enumerate(tiles):
                col, row = idx % 4, idx // 4
                with Image.open(tile) as img:
                    sheet.paste(img.convert("RGB").resize((256, 256)), (col * 256, row * 256))
                view_tag = "3/4" if row == 0 else "SIDE"
                draw.rectangle([col * 256 + 4, row * 256 + 4, col * 256 + 96, row * 256 + 22], fill=(10, 12, 18))
                draw.text((col * 256 + 8, row * 256 + 7), f"{int(idx * 12.5)}% {view_tag}", fill=(248, 250, 252))
                tile.unlink(missing_ok=True)
            out_png = previews_dir / f"{glb_path.stem}__{meta['safe']}_sheet.png"
            sheet.save(out_png, format="PNG")
            out_map[clip_name] = out_png
        return out_map
    except Exception:
        return {}
    finally:
        script_path.unlink(missing_ok=True)


def verify_art_directory(
    repo_dir: Path,
    blender_bin: str = "",
    render_previews: bool = True,
    max_triangles: int = 25000,
    require_game_sync: bool = True,
    game_models_rel: str | None = None,
) -> list[GlbCheckResult]:
    from smitharness.engines import detect_repo_engine, get_engine_adapter

    exports_dir = repo_dir / "art" / "exports"
    previews_dir = repo_dir / "art" / "previews"
    detected_engine = detect_repo_engine(repo_dir)
    if game_models_rel is not None:
        models_rel = game_models_rel
        has_game_project = True
    elif detected_engine is not None:
        adapter = get_engine_adapter(detected_engine)
        models_rel = adapter.asset_models_rel
        has_game_project = True
    else:
        models_rel = "game/assets/models"
        has_game_project = False
    game_models_dir = repo_dir / models_rel
    check_sync = require_game_sync and has_game_project
    default_max, overrides = _load_asset_budgets(repo_dir, max_triangles)

    results: list[GlbCheckResult] = []
    if not exports_dir.exists():
        return results
    for glb in sorted(exports_dir.rglob("*.glb")):
        rel = glb.relative_to(exports_dir)
        limit = overrides.get(rel.as_posix(), overrides.get(glb.name, default_max))
        res = verify_glb_file(glb, max_triangles=limit)
        if check_sync:
            mirrored = game_models_dir / rel
            if not mirrored.exists():
                res.game_synced = False
                res.issues.append(f"Exported GLB not synced to {models_rel}/{rel.as_posix()}")
                res.passed = False
            elif _sha256_file(glb) != _sha256_file(mirrored):
                res.game_synced = False
                res.issues.append(f"Stale copy at {models_rel}/{rel.as_posix()} (SHA-256 differs from art/exports)")
                res.passed = False
            else:
                res.game_synced = True
        if render_previews and blender_bin and Path(blender_bin).exists():
            preview_path = previews_dir / f"{glb.stem}.png"
            if render_glb_turntable(blender_bin, glb, preview_path):
                res.preview_png = str(preview_path.relative_to(repo_dir).as_posix())
            if res.animations:
                sheets = render_glb_animation_sheets(blender_bin, glb, previews_dir)
                res.animation_sheets = {
                    clip: str(path.relative_to(repo_dir).as_posix()) for clip, path in sheets.items()
                }
        results.append(res)
    return results
