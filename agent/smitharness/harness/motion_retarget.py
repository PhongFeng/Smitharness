from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from smitharness.harness.blender_pbr import render_glb_animation_sheets, verify_glb_file


# Canonical humanoid bone map aligned with Mixamo, CMU mocap, and Godot SkeletonProfileHumanoid
CANONICAL_BONE_ALIASES: dict[str, list[str]] = {
    "Hips": ["hips", "pelvis", "root_hips", "mixamorig:hips", "hip"],
    "Spine": ["spine", "lowerback", "spine1", "mixamorig:spine", "abdomen"],
    "Chest": ["chest", "spine2", "upperback", "thorax", "mixamorig:spine2", "spine1"],
    "Neck": ["neck", "neck1", "lowerneck", "mixamorig:neck"],
    "Head": ["head", "mixamorig:head"],
    "Shoulder_L": ["shoulder_l", "leftshoulder", "lcollar", "l_shoulder", "mixamorig:leftshoulder"],
    "UpperArm_L": ["upperarm_l", "leftarm", "leftupperarm", "lhumerus", "l_upperarm", "mixamorig:leftarm"],
    "Forearm_L": ["forearm_l", "leftforearm", "leftlowerarm", "lradius", "l_forearm", "mixamorig:leftforearm"],
    "Hand_L": ["hand_l", "lefthand", "lwrist", "l_hand", "mixamorig:lefthand"],
    "Shoulder_R": ["shoulder_r", "rightshoulder", "rcollar", "r_shoulder", "mixamorig:rightshoulder"],
    "UpperArm_R": ["upperarm_r", "rightarm", "rightupperarm", "rhumerus", "r_upperarm", "mixamorig:rightarm"],
    "Forearm_R": ["forearm_r", "rightforearm", "rightlowerarm", "rradius", "r_forearm", "mixamorig:rightforearm"],
    "Hand_R": ["hand_r", "righthand", "rwrist", "r_hand", "mixamorig:righthand"],
    "Thigh_L": ["thigh_l", "leftupleg", "leftupperleg", "lfemur", "l_thigh", "mixamorig:leftupleg"],
    "Shin_L": ["shin_l", "leftleg", "leftlowerleg", "ltibia", "l_shin", "mixamorig:leftleg"],
    "Foot_L": ["foot_l", "leftfoot", "lfoot", "l_foot", "mixamorig:leftfoot"],
    "Thigh_R": ["thigh_r", "rightupleg", "rightupperleg", "rfemur", "r_thigh", "mixamorig:rightupleg"],
    "Shin_R": ["shin_r", "rightleg", "rightlowerleg", "rtibia", "r_shin", "mixamorig:rightleg"],
    "Foot_R": ["foot_r", "rightfoot", "rfoot", "r_foot", "mixamorig:rightfoot"],
}


def search_motion_library(library_dir: Path, query: str = "") -> list[dict[str, Any]]:
    """Search ~/.smitharness/motion_library/index.json for matching real/biomechanical BVH clips."""
    idx_path = library_dir / "index.json"
    if not idx_path.exists():
        return []
    items = json.loads(idx_path.read_text(encoding="utf-8")).get("clips") or []
    q = query.strip().lower()
    if not q:
        return items
    tokens = [t for t in q.split() if t]
    scored: list[tuple[int, dict[str, Any]]] = []
    for item in items:
        hay = " ".join(
            [
                str(item.get("id", "")),
                str(item.get("title", "")),
                str(item.get("description", "")),
                " ".join(item.get("tags") or []),
            ]
        ).lower()
        hits = sum(1 for tok in tokens if tok in hay)
        if hits > 0:
            scored.append((hits, item))
    scored.sort(key=lambda x: -x[0])
    return [it for _, it in scored]


_RETARGET_BLENDER_PY = r"""
import bpy, json, math, os, sys
from mathutils import Euler, Matrix, Quaternion, Vector

argv = sys.argv
args = argv[argv.index("--") + 1:]
cfg = json.loads(args[0])

rig_path = cfg["rig_path"]
bvh_path = cfg["bvh_path"]
action_name = cfg["action_name"]
out_path = cfg["out_path"]
loop_clip = bool(cfg.get("loop", True))
in_place = bool(cfg.get("in_place", True))
start_frame = cfg.get("start_frame")
end_frame = cfg.get("end_frame")
aliases = cfg["aliases"]

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=rig_path)

target_arm = next((o for o in bpy.context.scene.objects if o.type == "ARMATURE"), None)
if target_arm is None:
    raise RuntimeError("No Armature found in target rig GLB")

# Keep existing NLA actions intact before importing BVH
existing_actions = set(bpy.data.actions)

bpy.ops.import_anim.bvh(
    filepath=bvh_path,
    axis_forward="-Z",
    axis_up="Y",
    use_fps_scale=True,
    update_scene_fps=False,
    update_scene_duration=False,
)
src_arm = next((o for o in bpy.context.scene.objects if o.type == "ARMATURE" and o != target_arm), None)
if src_arm is None or src_arm.animation_data is None or src_arm.animation_data.action is None:
    raise RuntimeError("Imported BVH did not produce a valid animated Armature")

src_action = src_arm.animation_data.action
f0, f1 = src_action.frame_range
f_start = int(start_frame) if start_frame is not None else int(round(f0))
f_end = int(end_frame) if end_frame is not None else int(round(f1))
if f_end <= f_start:
    f_end = f_start + 30

def canonical_of(name: str):
    key = name.strip().lower().replace(".", "_").replace(" ", "_")
    for canon, opts in aliases.items():
        if key == canon.lower() or key in opts:
            return canon
    return None

src_by_canon = {}
for pb in src_arm.pose.bones:
    c = canonical_of(pb.name)
    if c and c not in src_by_canon:
        src_by_canon[c] = pb.name

tgt_by_canon = {}
for pb in target_arm.pose.bones:
    c = canonical_of(pb.name)
    if c and c not in tgt_by_canon:
        tgt_by_canon[c] = pb.name

bone_pairs = [(tgt_by_canon[c], src_by_canon[c], c) for c in tgt_by_canon if c in src_by_canon]
if len(bone_pairs) < 4:
    raise RuntimeError(f"Too few matched humanoid bones ({len(bone_pairs)}): src={list(src_by_canon.keys())}, tgt={list(tgt_by_canon.keys())}")

# Record rest world orientations of both skeletons
scene = bpy.context.scene
src_rest = {b.name: (src_arm.matrix_world.to_3x3() @ b.matrix_local.to_3x3()).to_quaternion() for b in src_arm.data.bones}
tgt_rest = {b.name: (target_arm.matrix_world.to_3x3() @ b.matrix_local.to_3x3()).to_quaternion() for b in target_arm.data.bones}

# Ensure target animation data & create/replace target action
if target_arm.animation_data is None:
    target_arm.animation_data_create()

# Preserve existing actions on NLA tracks, replacing only the requested action_name
for tr in list(target_arm.animation_data.nla_tracks):
    if tr.name == action_name or any(s.action and s.action.name == action_name for s in tr.strips):
        target_arm.animation_data.nla_tracks.remove(tr)
old_act = bpy.data.actions.get(action_name)
if old_act is not None and old_act != src_action:
    bpy.data.actions.remove(old_act)

new_act = bpy.data.actions.new(name=action_name)
target_arm.animation_data.action = new_act
if hasattr(new_act, "slots") and hasattr(target_arm.animation_data, "action_slot"):
    try:
        if len(new_act.slots) == 0:
            slot = new_act.slots.new(id_type="OBJECT", name=target_arm.name)
        else:
            slot = new_act.slots[0]
        target_arm.animation_data.action_slot = slot
    except Exception:
        pass

for pb in target_arm.pose.bones:
    pb.rotation_mode = "QUATERNION"

# Capture initial hips reference for in-place Z bounce preservation
scene.frame_set(f_start)
bpy.context.view_layer.update()
hips_pair = next(((t, s) for t, s, c in bone_pairs if c == "Hips"), None)
hips_init_world = (src_arm.matrix_world @ src_arm.pose.bones[hips_pair[1]].matrix.translation) if hips_pair else Vector((0, 0, 0))
src_hips_len = max(src_arm.data.bones[hips_pair[1]].head_local.length, 0.5) if hips_pair else 1.0
tgt_hips_len = max(target_arm.data.bones[hips_pair[0]].head_local.length, 0.5) if hips_pair else 1.0
height_ratio = min(2.0, max(0.2, tgt_hips_len / src_hips_len))

# Sample frames & compute local quaternion rotations for each matched bone
n_frames = f_end - f_start + 1
sampled_rot = {t: [] for t, _, _ in bone_pairs}
sampled_hips_z = []

for i in range(n_frames):
    scene.frame_set(f_start + i)
    bpy.context.view_layer.update()
    if hips_pair:
        hw = src_arm.matrix_world @ src_arm.pose.bones[hips_pair[1]].matrix.translation
        sampled_hips_z.append((hw.z - hips_init_world.z) * height_ratio)
    for t_name, s_name, _ in bone_pairs:
        s_pb = src_arm.pose.bones[s_name]
        s_world_q = (src_arm.matrix_world.to_3x3() @ s_pb.matrix.to_3x3()).to_quaternion()
        # World delta from source rest pose
        delta_world = s_world_q @ src_rest[s_name].inverted()
        desired_tgt_world = delta_world @ tgt_rest[t_name]

        t_pb = target_arm.pose.bones[t_name]
        if t_pb.parent is not None:
            parent_world_q = (target_arm.matrix_world.to_3x3() @ t_pb.parent.matrix.to_3x3()).to_quaternion()
            parent_rest_q = tgt_rest[t_pb.parent.name]
            local_rest_q = parent_rest_q.inverted() @ tgt_rest[t_name]
            desired_local = (parent_world_q @ local_rest_q).inverted() @ desired_tgt_world
        else:
            desired_local = tgt_rest[t_name].inverted() @ desired_tgt_world
        desired_local.normalize()
        sampled_rot[t_name].append(desired_local)

# Optional seamless loop blend across last 6 frames into frame 0
blend_len = min(6, max(2, n_frames // 6)) if loop_clip and n_frames > 10 else 0
if blend_len > 0:
    for t_name in sampled_rot:
        qs = sampled_rot[t_name]
        q0 = qs[0]
        for k in range(blend_len):
            idx = n_frames - blend_len + k
            w = float(k + 1) / float(blend_len)
            qs[idx] = qs[idx].slerp(q0, w)
    if sampled_hips_z:
        z0 = sampled_hips_z[0]
        for k in range(blend_len):
            idx = n_frames - blend_len + k
            w = float(k + 1) / float(blend_len)
            sampled_hips_z[idx] = sampled_hips_z[idx] * (1.0 - w) + z0 * w

# Write clean keyframes starting at frame 1
for i in range(n_frames):
    out_f = 1 + i
    for t_name, _, canon in bone_pairs:
        pb = target_arm.pose.bones[t_name]
        pb.rotation_quaternion = sampled_rot[t_name][i]
        pb.keyframe_insert(data_path="rotation_quaternion", frame=out_f)
        if canon == "Hips" and in_place and sampled_hips_z:
            pb.location = Vector((0.0, sampled_hips_z[i], 0.0))
            pb.keyframe_insert(data_path="location", frame=out_f)

# Push new action onto its own NLA track (and remove temporary BVH armature & action)
track = target_arm.animation_data.nla_tracks.new()
track.name = action_name
track.strips.new(action_name, 1, new_act)
target_arm.animation_data.action = None

bpy.data.objects.remove(src_arm, do_unlink=True)
if src_action not in existing_actions:
    try:
        bpy.data.actions.remove(src_action)
    except Exception:
        pass

os.makedirs(os.path.dirname(out_path), exist_ok=True)
bpy.ops.export_scene.gltf(
    filepath=out_path,
    export_format="GLB",
    export_yup=True,
    export_apply=False,
    export_animations=True,
    export_nla_strips=True,
    export_materials="EXPORT",
    export_skins=True,
)
print("RETARGET_RESULT:" + json.dumps({"matched_bones": len(bone_pairs), "frames": n_frames, "action": action_name}))
"""


def retarget_bvh_to_glb(
    blender_bin: str,
    *,
    rig_glb: Path,
    bvh_path: Path,
    action_name: str,
    out_glb: Path,
    loop: bool = True,
    in_place: bool = True,
    start_frame: int | None = None,
    end_frame: int | None = None,
    mirror_to: Path | None = None,
    previews_dir: Path | None = None,
    timeout_sec: int = 180,
) -> dict[str, Any]:
    """Retarget a real/biomechanical BVH motion clip onto a skinned humanoid GLB via Blender 5.3."""
    if not Path(blender_bin).exists():
        raise RuntimeError(f"Blender binary not found: {blender_bin}")
    if not rig_glb.exists():
        raise RuntimeError(f"Target rig GLB not found: {rig_glb}")
    if not bvh_path.exists():
        raise RuntimeError(f"Source BVH clip not found: {bvh_path}")

    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as tf:
        tf.write(_RETARGET_BLENDER_PY)
        script_path = Path(tf.name)
    try:
        cfg_json = json.dumps(
            {
                "rig_path": str(rig_glb.resolve()),
                "bvh_path": str(bvh_path.resolve()),
                "action_name": action_name,
                "out_path": str(out_glb.resolve()),
                "loop": loop,
                "in_place": in_place,
                "start_frame": start_frame,
                "end_frame": end_frame,
                "aliases": CANONICAL_BONE_ALIASES,
            }
        )
        proc = subprocess.run(
            [blender_bin, "--background", "--factory-startup", "--python", str(script_path), "--", cfg_json],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        if proc.returncode != 0 or not out_glb.exists():
            raise RuntimeError(f"Blender BVH retarget failed (rc={proc.returncode}): {(proc.stderr or proc.stdout)[-800:]}")

        meta: dict[str, Any] = {}
        for line in proc.stdout.splitlines():
            if line.startswith("RETARGET_RESULT:"):
                meta = json.loads(line.split("RETARGET_RESULT:", 1)[1].strip())
        if mirror_to is not None:
            mirror_to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(out_glb, mirror_to)

        check = verify_glb_file(out_glb)
        sheets: dict[str, str] = {}
        if previews_dir is not None:
            rendered = render_glb_animation_sheets(blender_bin, out_glb, previews_dir)
            sheets = {k: str(v) for k, v in rendered.items()}
        out = check.to_dict()
        out["retarget"] = meta
        out["animation_sheets"] = sheets
        return out
    finally:
        script_path.unlink(missing_ok=True)
