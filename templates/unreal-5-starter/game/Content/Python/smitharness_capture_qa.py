"""Offscreen UnrealEditor-Cmd QA screenshot capture script for Scorecard v2 & Aesthetic Critic."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import unreal  # type: ignore


def main() -> int:
    out_dir = Path(os.environ.get("SMITHARNESS_QA_OUT_DIR", ".smitharness-qa"))
    out_dir.mkdir(parents=True, exist_ok=True)
    # Capture high-res editor/gameplay camera shots into out_dir (extend per milestone with camera bookmarks / Sequencer)
    shot_path = out_dir / "ue_01_overview.png"
    unreal.AutomationLibrary.take_high_res_screenshot(1280, 720, str(shot_path))
    unreal.log(f"SMITHARNESS_UE_QA_CAPTURED:{shot_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
