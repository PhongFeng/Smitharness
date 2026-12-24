from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .audio_dsp import verify_audio_directory
from .blender_pbr import render_glb_animation_sheets, render_glb_turntable, verify_art_directory, verify_glb_file
from .godot_3d import export_godot_web, verify_godot_project
from .web_qa import verify_web_build


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="smitharness-tool", description="Deterministic 3D game harness validators")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_b = sub.add_parser("blender-verify", help="Verify GLB PBR/polycount and render 4-angle preview")
    p_b.add_argument("--repo", default=".")
    p_b.add_argument("--glb", default="")
    p_b.add_argument("--blender", default="/Applications/Blender.app/Contents/MacOS/Blender")
    p_b.add_argument("--max-triangles", type=int, default=25000)

    p_a = sub.add_parser("audio-verify", help="Verify procedural WAV audio loudness & zero clipping")
    p_a.add_argument("--repo", default=".")

    p_g = sub.add_parser("godot-verify", help="Verify Godot 4 3D project import & headless tests")
    p_g.add_argument("--repo", default=".")
    p_g.add_argument("--godot", default="/Applications/Godot.app/Contents/MacOS/Godot")

    p_w = sub.add_parser("web-qa", help="Export Godot Web build and verify WebGL boot in Chrome")
    p_w.add_argument("--repo", default=".")
    p_w.add_argument("--out", default=".smitharness-verify")
    p_w.add_argument("--godot", default="/Applications/Godot.app/Contents/MacOS/Godot")
    p_w.add_argument("--chrome", default="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")

    args = parser.parse_args(argv)
    repo = Path(args.repo).resolve()

    if args.cmd == "blender-verify":
        if args.glb:
            glb_path = (repo / args.glb).resolve()
            res = verify_glb_file(glb_path, max_triangles=args.max_triangles)
            previews_dir = repo / "art" / "previews"
            preview = previews_dir / f"{glb_path.stem}.png"
            if render_glb_turntable(args.blender, glb_path, preview):
                res.preview_png = str(preview.relative_to(repo).as_posix())
            if res.animations:
                sheets = render_glb_animation_sheets(args.blender, glb_path, previews_dir)
                res.animation_sheets = {
                    clip: str(path.relative_to(repo).as_posix()) for clip, path in sheets.items()
                }
            print(json.dumps(res.to_dict(), ensure_ascii=False, indent=2))
            return 0 if res.passed else 1
        items = verify_art_directory(repo, blender_bin=args.blender, max_triangles=args.max_triangles)
        print(json.dumps([r.to_dict() for r in items], ensure_ascii=False, indent=2))
        return 0 if all(r.passed for r in items) else 1

    if args.cmd == "audio-verify":
        items = verify_audio_directory(repo)
        print(json.dumps([r.to_dict() for r in items], ensure_ascii=False, indent=2))
        return 0 if all(r.passed for r in items) else 1

    if args.cmd == "godot-verify":
        res = verify_godot_project(args.godot, repo)
        print(json.dumps(res.to_dict(), ensure_ascii=False, indent=2))
        return 0 if res.passed else 1

    if args.cmd == "web-qa":
        out = (repo / args.out).resolve()
        exp = export_godot_web(args.godot, repo, out)
        qa_script = repo / ".smitharness" / "qa_script.json"
        qa = (
            verify_web_build(
                Path(exp.web_dir),
                out / "screenshots",
                chrome_bin=args.chrome,
                qa_script_path=qa_script if qa_script.exists() else None,
            )
            if exp.passed
            else None
        )
        payload = {"export": exp.to_dict(), "web_qa": qa.to_dict() if qa else None}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if (exp.passed and qa is not None and qa.passed) else 1

    return 2


if __name__ == "__main__":
    sys.exit(main())
