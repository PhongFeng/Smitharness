from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from smitharness.config import AgentConfig
from smitharness.harness.blender_pbr import render_glb_turntable, verify_glb_file
from smitharness.harness.media_lock import acquire_media_lock, env_python
from smitharness.subagents.base import sanitized_env


_MFLUX_WORKER = r"""
import json, sys
from pathlib import Path

payload = json.loads(sys.argv[1])
from mflux.models.flux.variants.txt2img.flux import Flux1

flux = Flux1.from_name(
    model_name=payload.get("model") or "schnell",
    quantize=int(payload.get("quantize") or 4),
)
img = flux.generate_image(
    seed=int(payload.get("seed") or 42),
    prompt=payload["prompt"],
    num_inference_steps=int(payload.get("steps") or 4),
    width=int(payload.get("width") or 768),
    height=int(payload.get("height") or 768),
)
out = Path(payload["out_path"])
out.parent.mkdir(parents=True, exist_ok=True)
img.save(path=str(out))
print("MFLUX_OUT:" + str(out))
"""


_HUNYUAN3D_WORKER = r"""
import gc, json, os, shutil, sys, tempfile
from pathlib import Path

payload = json.loads(sys.argv[1])
vendor = Path(payload["vendor_dir"]) / "Hunyuan3D-2.1-mlx"
sys.path.insert(0, str(vendor / "hy3dshape"))
sys.path.insert(0, str(vendor / "hy3dpaint"))

import mlx.core as mx
from PIL import Image

img_in = Path(payload["image_path"])
out_glb = Path(payload["out_path"])
out_glb.parent.mkdir(parents=True, exist_ok=True)
textured = bool(payload.get("textured", True))
steps = int(payload.get("steps") or 30)
seed = int(payload.get("seed") or 42)
octree_res = int(payload.get("octree_resolution") or 256)
max_views = int(payload.get("max_num_view") or 6)
paint_res = int(payload.get("paint_resolution") or 512)

with tempfile.TemporaryDirectory(prefix="sh-hy3d-") as td:
    td_path = Path(td)
    clean_img = td_path / "subject_rgba.png"
    pil = Image.open(img_in)
    if pil.mode != "RGBA" and bool(payload.get("remove_bg", True)):
        try:
            from rembg import remove as rembg_remove
            pil = rembg_remove(pil)
        except Exception:
            pil = pil.convert("RGB")
    pil.save(clean_img)

    shape_glb = td_path / "shape.glb"
    from hy3dshape.pipeline_mlx import ShapePipeline

    shape_pipe = ShapePipeline.from_pretrained("dgrauet/hunyuan3d-2.1-mlx")
    mesh = shape_pipe(
        str(clean_img),
        num_inference_steps=steps,
        guidance_scale=5.5,
        octree_resolution=octree_res,
        seed=seed,
    )
    mesh.export(str(shape_glb))
    del shape_pipe, mesh
    gc.collect()
    try:
        mx.clear_cache()
    except Exception:
        pass

    if not textured:
        shutil.copy2(shape_glb, out_glb)
        print("HY3D_OUT:" + str(out_glb))
        sys.exit(0)

    from textureGenPipeline_mlx import Hunyuan3DPaintConfigMLX, Hunyuan3DPaintPipelineMLX

    textured_obj = td_path / "textured.obj"
    paint_cfg = Hunyuan3DPaintConfigMLX(max_num_view=max_views, resolution=paint_res)
    paint_pipe = Hunyuan3DPaintPipelineMLX(paint_cfg)
    paint_pipe(
        mesh_path=str(shape_glb),
        image_path=str(clean_img),
        output_mesh_path=str(textured_obj),
        use_remesh=True,
        save_glb=True,
    )
    textured_glb = td_path / "textured.glb"
    if not textured_glb.exists():
        raise RuntimeError(f"Stage 2 paint did not emit {textured_glb}")
    shutil.copy2(textured_glb, out_glb)
    print("HY3D_OUT:" + str(out_glb))
"""


_OPTIMIZE_MESH_BLENDER_PY = r"""
import bpy, json, math, os, sys
from mathutils import Vector

argv = sys.argv
args = argv[argv.index("--") + 1:]
cfg = json.loads(args[0])

in_path = cfg["in_path"]
out_path = cfg["out_path"]
target_tris = int(cfg.get("target_tris") or 5000)
height_m = float(cfg.get("height_m") or 0.0)
yaw_deg = float(cfg.get("yaw_deg") or 0.0)
bake_ao = bool(cfg.get("bake_ao", True))
max_tex_size = int(cfg.get("max_tex_size") or 1024)

bpy.ops.wm.read_factory_settings(use_empty=True)
ext = os.path.splitext(in_path)[1].lower()
if ext in (".glb", ".gltf"):
    bpy.ops.import_scene.gltf(filepath=in_path)
elif ext == ".obj":
    bpy.ops.wm.obj_import(filepath=in_path)
else:
    raise RuntimeError(f"Unsupported mesh input format: {ext}")

meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
if not meshes:
    raise RuntimeError("No meshes imported from input file")

# Apply transforms and join static prop meshes into a single clean game-ready mesh
bpy.ops.object.select_all(action="DESELECT")
for m in meshes:
    m.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
if len(meshes) > 1:
    bpy.ops.object.join()

obj = bpy.context.view_layer.objects.active
obj.name = os.path.splitext(os.path.basename(out_path))[0]

# Optional yaw alignment before centering
if abs(yaw_deg) > 1e-3:
    obj.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=False)

# Compute bounding box, normalize height if requested, center XY, ground min Z = 0
coords = [obj.matrix_world @ Vector(v) for v in obj.bound_box]
min_v = Vector((min(c.x for c in coords), min(c.y for c in coords), min(c.z for c in coords)))
max_v = Vector((max(c.x for c in coords), max(c.y for c in coords), max(c.z for c in coords)))
size = max_v - min_v
if height_m > 0.0 and size.z > 1e-4:
    scale = height_m / size.z
    obj.scale = (scale, scale, scale)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    coords = [obj.matrix_world @ Vector(v) for v in obj.bound_box]
    min_v = Vector((min(c.x for c in coords), min(c.y for c in coords), min(c.z for c in coords)))
    max_v = Vector((max(c.x for c in coords), max(c.y for c in coords), max(c.z for c in coords)))

cx = (min_v.x + max_v.x) * 0.5
cy = (min_v.y + max_v.y) * 0.5
obj.location = (-cx, -cy, -min_v.z)
bpy.ops.object.transform_apply(location=True, rotation=False, scale=False)

# Triangulate & decimate cleanly to WebGL budget (preserves UV coordinates)
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.mesh.remove_doubles(threshold=0.0005)
bpy.ops.mesh.quads_convert_to_tris()
bpy.ops.object.mode_set(mode="OBJECT")

cur_tris = len(obj.data.polygons)
if target_tris > 0 and cur_tris > target_tris:
    ratio = max(0.02, min(0.98, float(target_tris) / float(cur_tris)))
    mod = obj.modifiers.new("DecimateBudget", "DECIMATE")
    mod.ratio = ratio
    mod.use_collapse_triangulate = True
    bpy.ops.object.modifier_apply(modifier=mod.name)

# Ensure TEXCOORD_0 UV exists
if not obj.data.uv_layers:
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66.0), island_margin=0.02)
    bpy.ops.object.mode_set(mode="OBJECT")

# Smooth shading for organic AI-generated silhouettes
for poly in obj.data.polygons:
    poly.use_smooth = True

# Downscale oversized packed PBR textures for crisp WebGL 2.0 bundle budgets
if max_tex_size > 0:
    for img in bpy.data.images:
        try:
            w, h = img.size[0], img.size[1]
            if w > max_tex_size or h > max_tex_size:
                scale = float(max_tex_size) / float(max(w, h))
                nw = max(64, int(round(w * scale)))
                nh = max(64, int(round(h * scale)))
                img.scale(nw, nh)
                img.pack()
        except Exception:
            pass

# Sync viewport diffuse_color from Principled BSDF Base Color so untextured Workbench renders stay colorful
for mat in obj.data.materials:
    if mat is None or mat.node_tree is None:
        continue
    bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf and not bsdf.inputs["Base Color"].is_linked:
        mat.diffuse_color = tuple(bsdf.inputs["Base Color"].default_value)

# Ensure every material has Principled BSDF; never clobber existing image textures!
if not obj.data.materials:
    mat = bpy.data.materials.new("StylizedPBR")
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.72, 0.72, 0.72, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.65
    obj.data.materials.append(mat)

# Add subtle vertical/crevice vertex-color grounding depth for untextured meshes (exports natively as glTF COLOR_0)
has_tex = any(
    m is not None and m.node_tree is not None and any(n.type == "TEX_IMAGE" for n in m.node_tree.nodes)
    for m in obj.data.materials
)
if bake_ao and not has_tex:
    mesh = obj.data
    ca = mesh.color_attributes.get("AO_Tint") or mesh.color_attributes.new(name="AO_Tint", type="BYTE_COLOR", domain="CORNER")
    zs = [v.co.z for v in mesh.vertices]
    z_min, z_max = (min(zs), max(zs)) if zs else (0.0, 1.0)
    z_span = max(z_max - z_min, 1e-4)
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            v = mesh.vertices[mesh.loops[li].vertex_index]
            h_norm = max(0.0, min(1.0, (v.co.z - z_min) / z_span))
            up_fac = 0.5 + 0.5 * max(-1.0, min(1.0, v.normal.z))
            shade = 0.76 + 0.14 * h_norm + 0.10 * up_fac
            ca.data[li].color = (shade, shade, shade, 1.0)

os.makedirs(os.path.dirname(out_path), exist_ok=True)
bpy.ops.export_scene.gltf(
    filepath=out_path,
    export_format="GLB",
    export_yup=True,
    export_apply=True,
    export_materials="EXPORT",
    export_image_format="JPEG" if max_tex_size > 0 else "AUTO",
    export_image_quality=85,
    export_texcoords=True,
    export_normals=True,
)
print("OPT_OUT:" + out_path)
"""


def generate_concept_image(
    cfg: AgentConfig,
    *,
    prompt: str,
    out_path: Path,
    seed: int = 42,
    steps: int = 4,
    width: int = 768,
    height: int = 768,
    quantize: int = 4,
    timeout_sec: int = 900,
) -> dict[str, Any]:
    """Generate a clean studio concept reference image locally using Apple MLX FLUX (mflux)."""
    py = env_python(cfg.media.gen3d_env)
    if not py.exists():
        raise RuntimeError(f"gen-3d MLX environment not installed at {py}. Run deploy/install-media-engines.sh")
    with acquire_media_lock(cfg.media.lock_file):
        payload = {
            "prompt": prompt,
            "out_path": str(out_path.resolve()),
            "seed": seed,
            "steps": steps,
            "width": width,
            "height": height,
            "quantize": quantize,
        }
        env = sanitized_env({"HF_HUB_DISABLE_XET": "1"})
        proc = subprocess.run(
            [str(py), "-c", _MFLUX_WORKER, json.dumps(payload)],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            env=env,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"mflux concept image failed (rc={proc.returncode}): {(proc.stderr or proc.stdout)[-800:]}")
        if not out_path.exists():
            raise RuntimeError("mflux exited 0 but concept image file was not written")
        return {"passed": True, "path": str(out_path), "size_bytes": out_path.stat().st_size}


def generate_mesh_from_image(
    cfg: AgentConfig,
    *,
    image_path: Path,
    out_path: Path,
    textured: bool = True,
    steps: int = 30,
    seed: int = 42,
    timeout_sec: int = 1800,
) -> dict[str, Any]:
    """Generate a textured 3D GLB mesh from a single concept image using local Hunyuan3D-2.1-mlx."""
    py = env_python(cfg.media.gen3d_env)
    vendor_repo = Path(os.path.expanduser(cfg.media.vendor_dir)) / "Hunyuan3D-2.1-mlx"
    if not py.exists() or not vendor_repo.exists():
        raise RuntimeError(f"Hunyuan3D-2.1-mlx not installed at {vendor_repo}")
    if not image_path.exists():
        raise RuntimeError(f"Input concept image not found: {image_path}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with acquire_media_lock(cfg.media.lock_file):
        payload = {
            "vendor_dir": os.path.expanduser(cfg.media.vendor_dir),
            "image_path": str(image_path.resolve()),
            "out_path": str(out_path.resolve()),
            "textured": textured,
            "steps": steps,
            "seed": seed,
            "octree_resolution": 256,
            "max_num_view": 6,
            "paint_resolution": 512,
        }
        env = sanitized_env({"PYTORCH_ENABLE_MPS_FALLBACK": "1", "HF_HUB_DISABLE_XET": "1"})
        proc = subprocess.run(
            [str(py), "-c", _HUNYUAN3D_WORKER, json.dumps(payload)],
            cwd=str(vendor_repo),
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            env=env,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Hunyuan3D-2.1-mlx failed (rc={proc.returncode}): {(proc.stderr or proc.stdout)[-800:]}")
        if not out_path.exists():
            raise RuntimeError("Hunyuan3D-2.1-mlx exited 0 but output GLB was not created")
        return {"passed": True, "path": str(out_path), "size_bytes": out_path.stat().st_size}


def optimize_mesh_blender(
    blender_bin: str,
    *,
    in_path: Path,
    out_path: Path,
    target_tris: int = 5000,
    height_m: float = 0.0,
    yaw_deg: float = 0.0,
    bake_ao: bool = True,
    mirror_to: Path | None = None,
    preview_png: Path | None = None,
    timeout_sec: int = 180,
) -> dict[str, Any]:
    """Deterministically decimate, ground (Z=0), UV-unwrap, add AO PBR depth, and verify a GLB via Blender 5.3."""
    if not Path(blender_bin).exists():
        raise RuntimeError(f"Blender binary not found: {blender_bin}")
    if not in_path.exists():
        raise RuntimeError(f"Input mesh not found: {in_path}")

    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as tf:
        tf.write(_OPTIMIZE_MESH_BLENDER_PY)
        script_path = Path(tf.name)
    try:
        cfg_json = json.dumps(
            {
                "in_path": str(in_path.resolve()),
                "out_path": str(out_path.resolve()),
                "target_tris": target_tris,
                "height_m": height_m,
                "yaw_deg": yaw_deg,
                "bake_ao": bake_ao,
            }
        )
        proc = subprocess.run(
            [blender_bin, "--background", "--factory-startup", "--python", str(script_path), "--", cfg_json],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        if proc.returncode != 0 or not out_path.exists():
            raise RuntimeError(f"Blender mesh optimize failed (rc={proc.returncode}): {(proc.stderr or proc.stdout)[-800:]}")

        if mirror_to is not None:
            mirror_to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(out_path, mirror_to)

        check = verify_glb_file(out_path, max_triangles=max(target_tris + 1500, 25000))
        if preview_png is not None and render_glb_turntable(blender_bin, out_path, preview_png):
            check.preview_png = str(preview_png)
        return check.to_dict()
    finally:
        script_path.unlink(missing_ok=True)
