from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from smitharness.config import AgentConfig
from smitharness.harness.media_3d import generate_concept_image, generate_mesh_from_image, optimize_mesh_blender
from smitharness.harness.media_audio import generate_music, generate_sfx
from smitharness.harness.media_lock import probe_media_engines
from smitharness.harness.motion_retarget import retarget_bvh_to_glb, search_motion_library


def _load_cfg(config_path: str) -> AgentConfig:
    if config_path and Path(os.path.expanduser(config_path)).exists():
        return AgentConfig.load(os.path.expanduser(config_path))
    default_cfg = Path.home() / ".smitharness" / "config.yaml"
    if default_cfg.exists():
        return AgentConfig.load(default_cfg)
    return AgentConfig()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="smitharness-media",
        description="Local Apple Silicon AI multimodal asset engines (audio, 3D PBR, motion retargeting)",
    )
    parser.add_argument("--config", default="", help="Optional path to agent config.yaml")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="Probe installed local AI media engines & motion library")

    p_mus = sub.add_parser("audio-music", help="Generate looping game BGM locally with ACE-Step 1.5")
    p_mus.add_argument("--prompt", required=True)
    p_mus.add_argument("--out", required=True, help="Output .ogg or .wav path (e.g. audio/exports/bgm_swim.ogg)")
    p_mus.add_argument("--mirror", default="", help="Optional game mirror path (e.g. game/assets/audio/bgm_swim.ogg)")
    p_mus.add_argument("--preview", default="", help="Optional spectrogram PNG output path")
    p_mus.add_argument("--bpm", type=int, default=120)
    p_mus.add_argument("--duration", type=float, default=20.0)
    p_mus.add_argument("--seed", type=int, default=42)
    p_mus.add_argument("--steps", type=int, default=8)
    p_mus.add_argument("--no-loop", action="store_true")

    p_sfx = sub.add_parser("audio-sfx", help="Generate realistic game Foley/SFX locally with TangoFlux")
    p_sfx.add_argument("--prompt", required=True)
    p_sfx.add_argument("--out", required=True, help="Output .wav or .ogg path (e.g. audio/exports/sfx_splash.wav)")
    p_sfx.add_argument("--mirror", default="", help="Optional game mirror path (e.g. game/assets/audio/sfx_splash.wav)")
    p_sfx.add_argument("--preview", default="", help="Optional spectrogram PNG output path")
    p_sfx.add_argument("--duration", type=float, default=2.5)
    p_sfx.add_argument("--seed", type=int, default=42)
    p_sfx.add_argument("--steps", type=int, default=35)
    p_sfx.add_argument("--guidance", type=float, default=4.5)
    p_sfx.add_argument("--stereo", action="store_true")

    p_img = sub.add_parser("concept-image", help="Generate isolated 3D concept reference PNG with mflux (MLX FLUX)")
    p_img.add_argument("--prompt", required=True)
    p_img.add_argument("--out", required=True)
    p_img.add_argument("--seed", type=int, default=42)
    p_img.add_argument("--steps", type=int, default=4)
    p_img.add_argument("--width", type=int, default=768)
    p_img.add_argument("--height", type=int, default=768)

    p_mesh = sub.add_parser("mesh-gen", help="Convert concept PNG to textured 3D GLB with Hunyuan3D-2.1-mlx")
    p_mesh.add_argument("--image", required=True)
    p_mesh.add_argument("--out", required=True)
    p_mesh.add_argument("--no-texture", action="store_true")
    p_mesh.add_argument("--steps", type=int, default=30)
    p_mesh.add_argument("--seed", type=int, default=42)

    p_opt = sub.add_parser("mesh-optimize", help="Decimate, ground (Z=0), UV-unwrap & add AO PBR depth via Blender 5.3")
    p_opt.add_argument("--in", dest="in_path", required=True)
    p_opt.add_argument("--out", required=True)
    p_opt.add_argument("--mirror", default="")
    p_opt.add_argument("--preview", default="")
    p_opt.add_argument("--target-tris", type=int, default=5000)
    p_opt.add_argument("--height-m", type=float, default=0.0)
    p_opt.add_argument("--yaw-deg", type=float, default=0.0)
    p_opt.add_argument("--no-ao", action="store_true")

    p_ms = sub.add_parser("motion-search", help="Search local real/biomechanical BVH motion library")
    p_ms.add_argument("--query", default="")

    p_mr = sub.add_parser("motion-retarget", help="Retarget BVH motion onto a rigged humanoid GLB via Blender 5.3")
    p_mr.add_argument("--rig", required=True, help="Input rigged athlete GLB")
    p_mr.add_argument("--bvh", required=True, help="BVH clip path or clip ID from motion-search")
    p_mr.add_argument("--action", required=True, help="Output NLA action name (e.g. RunSprint, SwimStroke)")
    p_mr.add_argument("--out", required=True, help="Output GLB path")
    p_mr.add_argument("--mirror", default="")
    p_mr.add_argument("--previews-dir", default="art/previews")
    p_mr.add_argument("--start-frame", type=int, default=None)
    p_mr.add_argument("--end-frame", type=int, default=None)
    p_mr.add_argument("--no-loop", action="store_true")
    p_mr.add_argument("--keep-root-motion", action="store_true")

    args = parser.parse_args(argv)
    cfg = _load_cfg(args.config)

    if args.cmd == "status":
        print(json.dumps(probe_media_engines(cfg), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "audio-music":
        out = Path(args.out).resolve()
        preview = Path(args.preview) if args.preview else (out.parent.parent / "previews" / f"{out.stem}.png")
        res = generate_music(
            cfg,
            prompt=args.prompt,
            out_path=out,
            bpm=args.bpm,
            duration=args.duration,
            seed=args.seed,
            steps=args.steps,
            loop=not args.no_loop,
            mirror_to=Path(args.mirror) if args.mirror else None,
            preview_png=preview,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("passed") else 1

    if args.cmd == "audio-sfx":
        out = Path(args.out).resolve()
        preview = Path(args.preview) if args.preview else (out.parent.parent / "previews" / f"{out.stem}.png")
        res = generate_sfx(
            cfg,
            prompt=args.prompt,
            out_path=out,
            duration=args.duration,
            seed=args.seed,
            steps=args.steps,
            guidance=args.guidance,
            mono=not args.stereo,
            mirror_to=Path(args.mirror) if args.mirror else None,
            preview_png=preview,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("passed") else 1

    if args.cmd == "concept-image":
        res = generate_concept_image(
            cfg,
            prompt=args.prompt,
            out_path=Path(args.out),
            seed=args.seed,
            steps=args.steps,
            width=args.width,
            height=args.height,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("passed") else 1

    if args.cmd == "mesh-gen":
        res = generate_mesh_from_image(
            cfg,
            image_path=Path(args.image),
            out_path=Path(args.out),
            textured=not args.no_texture,
            steps=args.steps,
            seed=args.seed,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("passed") else 1

    if args.cmd == "mesh-optimize":
        out = Path(args.out).resolve()
        preview = Path(args.preview) if args.preview else (out.parent.parent / "previews" / f"{out.stem}.png")
        res = optimize_mesh_blender(
            cfg.tools.blender,
            in_path=Path(args.in_path),
            out_path=out,
            target_tris=args.target_tris,
            height_m=args.height_m,
            yaw_deg=args.yaw_deg,
            bake_ao=not args.no_ao,
            mirror_to=Path(args.mirror) if args.mirror else None,
            preview_png=preview,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("passed") else 1

    if args.cmd == "motion-search":
        lib_dir = Path(os.path.expanduser(cfg.media.motion_library_dir))
        clips = search_motion_library(lib_dir, args.query)
        print(json.dumps({"library_dir": str(lib_dir), "count": len(clips), "clips": clips}, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "motion-retarget":
        lib_dir = Path(os.path.expanduser(cfg.media.motion_library_dir))
        bvh_arg = Path(args.bvh)
        start_f, end_f = args.start_frame, args.end_frame
        if not bvh_arg.exists():
            # Allow passing clip ID from motion_library/index.json
            matches = [c for c in search_motion_library(lib_dir) if c.get("id") == args.bvh]
            if not matches:
                print(
                    json.dumps({"passed": False, "error": f"BVH file or motion_library clip ID not found: {args.bvh}"}),
                    flush=True,
                )
                return 1
            clip = matches[0]
            bvh_arg = lib_dir / clip["file"]
            if start_f is None and clip.get("start_frame") is not None:
                start_f = int(clip["start_frame"])
            if end_f is None and clip.get("end_frame") is not None:
                end_f = int(clip["end_frame"])
        out = Path(args.out)
        res = retarget_bvh_to_glb(
            cfg.tools.blender,
            rig_glb=Path(args.rig),
            bvh_path=bvh_arg,
            action_name=args.action,
            out_glb=out,
            loop=not args.no_loop,
            in_place=not args.keep_root_motion,
            start_frame=start_f,
            end_frame=end_f,
            mirror_to=Path(args.mirror) if args.mirror else None,
            previews_dir=Path(args.previews_dir) if args.previews_dir else None,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("passed") else 1

    return 2


if __name__ == "__main__":
    sys.exit(main())
