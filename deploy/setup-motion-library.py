#!/usr/bin/env python3
"""Initialize ~/.smitharness/motion_library with real CMU mocap BVHs + biomechanical sport BVH templates.

Every BVH uses canonical humanoid joint names aligned with Smitharness's motion_retarget.py
so any character following the Standard Humanoid Rig Contract can retarget clips cleanly.
"""
from __future__ import annotations

import json
import math
import os
import urllib.request
from pathlib import Path
from typing import Any


# Clean canonical humanoid BVH hierarchy (Y-up, Z-forward, meters, 30 fps)
_BVH_HIERARCHY = """HIERARCHY
ROOT Hips
{
  OFFSET 0.0000 0.9500 0.0000
  CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation
  JOINT Spine
  {
    OFFSET 0.0000 0.1400 0.0000
    CHANNELS 3 Zrotation Xrotation Yrotation
    JOINT Chest
    {
      OFFSET 0.0000 0.1800 0.0000
      CHANNELS 3 Zrotation Xrotation Yrotation
      JOINT Neck
      {
        OFFSET 0.0000 0.2000 0.0000
        CHANNELS 3 Zrotation Xrotation Yrotation
        JOINT Head
        {
          OFFSET 0.0000 0.0900 0.0000
          CHANNELS 3 Zrotation Xrotation Yrotation
          End Site
          {
            OFFSET 0.0000 0.1800 0.0000
          }
        }
      }
      JOINT LeftShoulder
      {
        OFFSET 0.0600 0.1500 0.0000
        CHANNELS 3 Zrotation Xrotation Yrotation
        JOINT LeftArm
        {
          OFFSET 0.1200 0.0000 0.0000
          CHANNELS 3 Zrotation Xrotation Yrotation
          JOINT LeftForeArm
          {
            OFFSET 0.0000 -0.2800 0.0000
            CHANNELS 3 Zrotation Xrotation Yrotation
            JOINT LeftHand
            {
              OFFSET 0.0000 -0.2600 0.0000
              CHANNELS 3 Zrotation Xrotation Yrotation
              End Site
              {
                OFFSET 0.0000 -0.1000 0.0000
              }
            }
          }
        }
      }
      JOINT RightShoulder
      {
        OFFSET -0.0600 0.1500 0.0000
        CHANNELS 3 Zrotation Xrotation Yrotation
        JOINT RightArm
        {
          OFFSET -0.1200 0.0000 0.0000
          CHANNELS 3 Zrotation Xrotation Yrotation
          JOINT RightForeArm
          {
            OFFSET 0.0000 -0.2800 0.0000
            CHANNELS 3 Zrotation Xrotation Yrotation
            JOINT RightHand
            {
              OFFSET 0.0000 -0.2600 0.0000
              CHANNELS 3 Zrotation Xrotation Yrotation
              End Site
              {
                OFFSET 0.0000 -0.1000 0.0000
              }
            }
          }
        }
      }
    }
  }
  JOINT LeftUpLeg
  {
    OFFSET 0.1000 -0.0500 0.0000
    CHANNELS 3 Zrotation Xrotation Yrotation
    JOINT LeftLeg
    {
      OFFSET 0.0000 -0.4300 0.0000
      CHANNELS 3 Zrotation Xrotation Yrotation
      JOINT LeftFoot
      {
        OFFSET 0.0000 -0.4200 0.0000
        CHANNELS 3 Zrotation Xrotation Yrotation
        End Site
        {
          OFFSET 0.0000 -0.0500 0.1400
        }
      }
    }
  }
  JOINT RightUpLeg
  {
    OFFSET -0.1000 -0.0500 0.0000
    CHANNELS 3 Zrotation Xrotation Yrotation
    JOINT RightLeg
    {
      OFFSET 0.0000 -0.4300 0.0000
      CHANNELS 3 Zrotation Xrotation Yrotation
      JOINT RightFoot
      {
        OFFSET 0.0000 -0.4200 0.0000
        CHANNELS 3 Zrotation Xrotation Yrotation
        End Site
        {
          OFFSET 0.0000 -0.0500 0.1400
        }
      }
    }
  }
}
"""

_JOINT_ORDER = [
    "Hips",
    "Spine",
    "Chest",
    "Neck",
    "Head",
    "LeftShoulder",
    "LeftArm",
    "LeftForeArm",
    "LeftHand",
    "RightShoulder",
    "RightArm",
    "RightForeArm",
    "RightHand",
    "LeftUpLeg",
    "LeftLeg",
    "LeftFoot",
    "RightUpLeg",
    "RightLeg",
    "RightFoot",
]


def _write_bvh(path: Path, frames: list[tuple[tuple[float, float, float], dict[str, tuple[float, float, float]]]], fps: float = 30.0) -> None:
    lines = [_BVH_HIERARCHY.rstrip(), "MOTION", f"Frames: {len(frames)}", f"Frame Time: {1.0 / fps:.6f}"]
    for pos, rots in frames:
        vals: list[float] = [pos[0], pos[1], pos[2]]
        for j in _JOINT_ORDER:
            rz, rx, ry = rots.get(j, (0.0, 0.0, 0.0))
            vals.extend([rz, rx, ry])
        lines.append(" ".join(f"{v:.4f}" for v in vals))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _gen_swim_freestyle(n: int = 48) -> list[tuple[tuple[float, float, float], dict[str, tuple[float, float, float]]]]:
    """Biomechanical horizontal freestyle swimming: 42-deg body roll, high-elbow catch/pull/recovery, head breath, 6-beat flutter kick."""
    out = []
    for i in range(n):
        p = 2.0 * math.pi * (i / float(n))
        roll = 34.0 * math.sin(p)  # body roll around longitudinal axis
        # Left arm phase p, Right arm phase p + pi
        def arm_kin(ph: float, side: float) -> tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]:
            # High-elbow overwater recovery (sin > 0) vs deep catch & pull underwater (sin <= 0)
            s = math.sin(ph)
            c = math.cos(ph)
            # Shoulder flexion/extension (rx): reaches forward (-165 deg overhead from down rest) -> sweeps down past hip (+25 deg)
            pitch = -72.0 - 92.0 * c  # smooth full 360-like reach-pull-exit-recovery
            abduct = side * (16.0 + 28.0 * max(0.0, s))  # high-elbow outward clearance on recovery
            yaw = side * (18.0 * s)
            # Elbow bends sharply during catch (mid-pull) and high-elbow recovery, extends at entry/exit
            elbow_flex = 24.0 + 58.0 * (abs(s) ** 0.85)
            # Shoulder girdle reach
            sh = (side * 8.0 * c, -10.0 * c, side * 12.0 * s)
            return sh, (abduct, pitch, yaw), (0.0, -elbow_flex, 0.0)

        l_sh, l_arm, l_fa = arm_kin(p, 1.0)
        r_sh, r_arm, r_fa = arm_kin(p + math.pi, -1.0)

        # 6-beat streamlined flutter kick (tight hip whip, slight supple knee flex)
        k = 3.0 * p
        l_hip_x = 13.0 * math.sin(k)
        r_hip_x = -13.0 * math.sin(k)
        l_knee_x = max(2.0, 11.0 * math.sin(k - 0.6) + 9.0)
        r_knee_x = max(2.0, -11.0 * math.sin(k - 0.6) + 9.0)
        l_ankle_x = 32.0 + 8.0 * math.sin(k - 1.2)
        r_ankle_x = 32.0 - 8.0 * math.sin(k - 1.2)

        # Head turns gently to breathe on right-side roll peak
        breath_yaw = 32.0 * max(0.0, math.sin(p)) ** 2
        rots = {
            "Hips": (0.0, 84.0, roll * 0.65),
            "Spine": (0.0, 4.0, roll * 0.25),
            "Chest": (0.0, 3.0, roll * 0.35),
            "Neck": (0.0, -14.0, -roll * 0.5),
            "Head": (0.0, -12.0, breath_yaw - roll * 0.3),
            "LeftShoulder": l_sh,
            "LeftArm": l_arm,
            "LeftForeArm": l_fa,
            "LeftHand": (0.0, -8.0, 0.0),
            "RightShoulder": r_sh,
            "RightArm": r_arm,
            "RightForeArm": r_fa,
            "RightHand": (0.0, -8.0, 0.0),
            "LeftUpLeg": (0.0, l_hip_x, 0.0),
            "LeftLeg": (0.0, l_knee_x, 0.0),
            "LeftFoot": (0.0, l_ankle_x, 0.0),
            "RightUpLeg": (0.0, r_hip_x, 0.0),
            "RightLeg": (0.0, r_knee_x, 0.0),
            "RightFoot": (0.0, r_ankle_x, 0.0),
        }
        out.append(((0.0, 0.72 + 0.025 * math.cos(2.0 * p), 0.0), rots))
    return out


def _gen_run_sprint(n: int = 30) -> list[tuple[tuple[float, float, float], dict[str, tuple[float, float, float]]]]:
    """Athletic sprint biomechanics: pelvic spring & tilt, spinal counter-rotation, bent-elbow reciprocal drive, knee lift & heel kick."""
    out = []
    for i in range(n):
        p = 2.0 * math.pi * (i / float(n))
        # Double-frequency vertical bounce (peak during flight phases)
        bounce = 0.065 * abs(math.sin(p))
        hip_yaw = 10.0 * math.sin(p)
        hip_roll = 5.5 * math.cos(p)
        chest_yaw = -16.0 * math.sin(p)

        # Legs: hip flexion (- = forward lift, + = trailing pushoff), knee flexion (+ = bend back)
        def leg_kin(ph: float) -> tuple[float, float, float]:
            s = math.sin(ph)
            c = math.cos(ph)
            hip_x = -8.0 - 46.0 * s  # -54 deg high knee drive to +38 deg rear extension
            # Knee peaks ~105 deg during swing recovery, ~18 deg near ground strike
            knee_x = 54.0 + 46.0 * math.sin(ph - 1.15)
            knee_x = max(12.0, min(105.0, knee_x))
            ankle_x = -12.0 + 22.0 * c
            return hip_x, knee_x, ankle_x

        l_hx, l_kx, l_ax = leg_kin(p)
        r_hx, r_kx, r_ax = leg_kin(p + math.pi)

        # Arms: opposite phase to legs! Relaxed shoulders, elbows locked ~85-100 deg swinging waist-to-chest
        def arm_kin(ph: float, side: float) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
            s = math.sin(ph)
            # Shoulder swings -42 deg forward (cheek/chest height) to +48 deg back (past hip)
            sh_x = 6.0 + 44.0 * s
            sh_z = side * 9.0
            sh_y = -side * (10.0 + 6.0 * s)
            # Elbow stays bent 85..105 deg (never straight, wrists always below shoulder!)
            el_x = -88.0 - 14.0 * max(0.0, -s)
            return (sh_z, sh_x, sh_y), (0.0, el_x, 0.0)

        l_arm, l_fa = arm_kin(p, 1.0)
        r_arm, r_fa = arm_kin(p + math.pi, -1.0)

        rots = {
            "Hips": (hip_roll, 9.0, hip_yaw),
            "Spine": (-hip_roll * 0.5, 6.0, -hip_yaw * 0.6),
            "Chest": (-hip_roll * 0.4, 5.0, chest_yaw),
            "Neck": (0.0, -7.0, -chest_yaw * 0.5),
            "Head": (0.0, -6.0, -chest_yaw * 0.4),
            "LeftShoulder": (3.0, 2.0, 0.0),
            "LeftArm": l_arm,
            "LeftForeArm": l_fa,
            "LeftHand": (0.0, -6.0, 0.0),
            "RightShoulder": (-3.0, 2.0, 0.0),
            "RightArm": r_arm,
            "RightForeArm": r_fa,
            "RightHand": (0.0, -6.0, 0.0),
            "LeftUpLeg": (0.0, l_hx, 0.0),
            "LeftLeg": (0.0, l_kx, 0.0),
            "LeftFoot": (0.0, l_ax, 0.0),
            "RightUpLeg": (0.0, r_hx, 0.0),
            "RightLeg": (0.0, r_kx, 0.0),
            "RightFoot": (0.0, r_ax, 0.0),
        }
        out.append(((0.0, 0.93 + bounce, 0.0), rots))
    return out


def _gen_bike_pedal(n: int = 36) -> list[tuple[tuple[float, float, float], dict[str, tuple[float, float, float]]]]:
    """Aero road-cycling seated tuck: forward spine pitch, hands steady on drop bars, smooth circular crank cadence."""
    out = []
    for i in range(n):
        p = 2.0 * math.pi * (i / float(n))
        sway = 2.5 * math.sin(p)

        def pedal_leg(ph: float) -> tuple[float, float, float]:
            # Top dead center (high knee, hip=-88, knee=104) -> Bottom dead center (extended, hip=-28, knee=26)
            s = math.sin(ph)
            c = math.cos(ph)
            hip_x = -58.0 - 30.0 * s
            knee_x = 65.0 + 38.0 * math.sin(ph + 0.35)
            ankle_x = -8.0 + 16.0 * c
            return hip_x, knee_x, ankle_x

        l_hx, l_kx, l_ax = pedal_leg(p)
        r_hx, r_kx, r_ax = pedal_leg(p + math.pi)
        rots = {
            "Hips": (sway * 0.6, 20.0, 0.0),
            "Spine": (-sway * 0.3, 18.0, 0.0),
            "Chest": (-sway * 0.3, 14.0, 0.0),
            "Neck": (0.0, -24.0, 0.0),
            "Head": (0.0, -18.0, 0.0),
            "LeftShoulder": (4.0, -10.0, 0.0),
            "LeftArm": (6.0, -64.0 + sway, -6.0),
            "LeftForeArm": (0.0, -34.0, 0.0),
            "LeftHand": (0.0, 14.0, 0.0),
            "RightShoulder": (-4.0, -10.0, 0.0),
            "RightArm": (-6.0, -64.0 - sway, 6.0),
            "RightForeArm": (0.0, -34.0, 0.0),
            "RightHand": (0.0, 14.0, 0.0),
            "LeftUpLeg": (0.0, l_hx, 0.0),
            "LeftLeg": (0.0, l_kx, 0.0),
            "LeftFoot": (0.0, l_ax, 0.0),
            "RightUpLeg": (0.0, r_hx, 0.0),
            "RightLeg": (0.0, r_kx, 0.0),
            "RightFoot": (0.0, r_ax, 0.0),
        }
        out.append(((0.0, 0.96, 0.0), rots))
    return out


def _gen_transition_hurry(n: int = 32) -> list[tuple[tuple[float, float, float], dict[str, tuple[float, float, float]]]]:
    """Energetic transition corral gear-swap crouch & quick-step rhythm."""
    out = []
    for i in range(n):
        p = 2.0 * math.pi * (i / float(n))
        crouch = 18.0 + 10.0 * math.sin(p)
        rots = {
            "Hips": (3.0 * math.sin(p), crouch * 0.5, 8.0 * math.cos(p)),
            "Spine": (0.0, crouch * 0.5, -5.0 * math.cos(p)),
            "Chest": (0.0, 8.0, 10.0 * math.sin(p)),
            "Neck": (0.0, -10.0, 0.0),
            "Head": (0.0, -8.0, 6.0 * math.sin(p)),
            "LeftArm": (14.0, -52.0 - 22.0 * math.sin(p), -18.0),
            "LeftForeArm": (0.0, -78.0 - 15.0 * math.cos(p), 0.0),
            "RightArm": (-14.0, -52.0 + 22.0 * math.sin(p), 18.0),
            "RightForeArm": (0.0, -78.0 + 15.0 * math.cos(p), 0.0),
            "LeftUpLeg": (0.0, -24.0 - 12.0 * math.sin(p), 0.0),
            "LeftLeg": (0.0, 36.0 + 16.0 * math.sin(p), 0.0),
            "RightUpLeg": (0.0, -24.0 + 12.0 * math.sin(p), 0.0),
            "RightLeg": (0.0, 36.0 - 16.0 * math.sin(p), 0.0),
        }
        out.append(((0.0, 0.88 - 0.04 * math.sin(p), 0.0), rots))
    return out


def _gen_celebrate(n: int = 40) -> list[tuple[tuple[float, float, float], dict[str, tuple[float, float, float]]]]:
    """Jubilant arms-up finish celebration with lively bounce and fist pumps."""
    out = []
    for i in range(n):
        p = 2.0 * math.pi * (i / float(n))
        hop = 0.09 * max(0.0, math.sin(2.0 * p))
        pump = 14.0 * math.sin(2.0 * p)
        rots = {
            "Hips": (4.0 * math.sin(p), -4.0, 6.0 * math.sin(p)),
            "Spine": (0.0, -6.0, 0.0),
            "Chest": (0.0, -8.0, 0.0),
            "Neck": (0.0, -4.0, 0.0),
            "Head": (0.0, -8.0, 6.0 * math.sin(p)),
            "LeftShoulder": (12.0, 0.0, 0.0),
            "LeftArm": (28.0 + pump * 0.4, -148.0 + pump, 0.0),
            "LeftForeArm": (0.0, -28.0 - abs(pump), 0.0),
            "RightShoulder": (-12.0, 0.0, 0.0),
            "RightArm": (-28.0 - pump * 0.4, -148.0 - pump, 0.0),
            "RightForeArm": (0.0, -28.0 - abs(pump), 0.0),
            "LeftUpLeg": (0.0, -14.0 * max(0.0, math.sin(2.0 * p)), 0.0),
            "LeftLeg": (0.0, 24.0 * max(0.0, math.sin(2.0 * p)), 0.0),
            "RightUpLeg": (0.0, -14.0 * max(0.0, math.sin(2.0 * p)), 0.0),
            "RightLeg": (0.0, 24.0 * max(0.0, math.sin(2.0 * p)), 0.0),
        }
        out.append(((0.0, 0.95 + hop, 0.0), rots))
    return out


# Optional real CMU mocap BVHs fetched from una-dinosauria/cmu-mocap (public open academic mocap)
_CMU_CLIPS = [
    {
        "id": "cmu_run_sprint",
        "title": "CMU Optical Mocap Fast Run / Sprint (09_01)",
        "url": "https://raw.githubusercontent.com/una-dinosauria/cmu-mocap/master/data/009/09_01.bvh",
        "file": "cmu/09_01_sprint.bvh",
        "tags": ["run", "sprint", "locomotion", "cmu", "mocap", "triathlon"],
        "description": "Real optical motion capture of athletic fast sprinting (CMU subject 09).",
        "start_frame": 15,
        "end_frame": 75,
    },
    {
        "id": "cmu_jog_steady",
        "title": "CMU Optical Mocap Steady Run / Jog (02_03)",
        "url": "https://raw.githubusercontent.com/una-dinosauria/cmu-mocap/master/data/002/02_03.bvh",
        "file": "cmu/02_03_jog.bvh",
        "tags": ["run", "jog", "locomotion", "cmu", "mocap"],
        "description": "Real optical motion capture of steady rhythmic jogging (CMU subject 02).",
        "start_frame": 20,
        "end_frame": 90,
    },
    {
        "id": "cmu_walk_normal",
        "title": "CMU Optical Mocap Natural Walk (02_01)",
        "url": "https://raw.githubusercontent.com/una-dinosauria/cmu-mocap/master/data/002/02_01.bvh",
        "file": "cmu/02_01_walk.bvh",
        "tags": ["walk", "locomotion", "cmu", "mocap"],
        "description": "Real optical motion capture of natural human walking (CMU subject 02).",
        "start_frame": 20,
        "end_frame": 95,
    },
]


def build_library(lib_dir: Path) -> None:
    lib_dir.mkdir(parents=True, exist_ok=True)
    clips: list[dict[str, Any]] = []

    bio_specs = [
        ("swim_freestyle", "Biomechanical Freestyle Swim Stroke", "bio/swim_freestyle.bvh", ["swim", "freestyle", "water", "triathlon"], "Horizontal freestyle swim with 34-deg body roll, high-elbow catch/recovery, head breathing turn, and 6-beat flutter kick.", _gen_swim_freestyle, 48),
        ("run_sprint", "Biomechanical Athletic Sprint Cycle", "bio/run_sprint.bvh", ["run", "sprint", "athletic", "triathlon"], "Reciprocal athletic sprinting with pelvic spring, spinal counter-twist, waist-level bent-elbow drive, and high knee lift.", _gen_run_sprint, 30),
        ("bike_aero_pedal", "Biomechanical Aero Road Cycling Pedal", "bio/bike_aero_pedal.bvh", ["bike", "cycling", "aero", "triathlon"], "Seated aero cycling tuck with steady drop-bar grip and smooth circular crank pedaling.", _gen_bike_pedal, 36),
        ("transition_hurry", "Triathlon Transition Gear-Swap Hurry", "bio/transition_hurry.bvh", ["transition", "t1", "t2", "triathlon"], "Energetic transition corral gear-change motion.", _gen_transition_hurry, 32),
        ("victory_celebrate", "Finish Line Victory Celebration", "bio/victory_celebrate.bvh", ["celebrate", "victory", "finish", "triathlon"], "Jubilant finish-line arms-up celebration with athletic bounce.", _gen_celebrate, 40),
    ]
    for cid, title, rel, tags, desc, fn, nframes in bio_specs:
        _write_bvh(lib_dir / rel, fn(nframes), fps=30.0)
        clips.append(
            {
                "id": cid,
                "title": title,
                "source": "smitharness_biomechanical",
                "file": rel,
                "fps": 30,
                "start_frame": 1,
                "end_frame": nframes,
                "tags": tags,
                "description": desc,
            }
        )

    # Best-effort download of real CMU optical mocap BVH files
    for cmu in _CMU_CLIPS:
        dest = lib_dir / cmu["file"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            try:
                req = urllib.request.Request(cmu["url"], headers={"User-Agent": "Smitharness/2.5"})
                with urllib.request.urlopen(req, timeout=20) as resp:
                    data = resp.read()
                if b"HIERARCHY" in data and b"MOTION" in data:
                    dest.write_bytes(data)
            except Exception as exc:
                print(f"[warn] could not fetch {cmu['id']}: {exc}")
        if dest.exists():
            clips.append(
                {
                    "id": cmu["id"],
                    "title": cmu["title"],
                    "source": "cmu_mocap",
                    "file": cmu["file"],
                    "fps": 120,
                    "start_frame": cmu["start_frame"],
                    "end_frame": cmu["end_frame"],
                    "tags": cmu["tags"],
                    "description": cmu["description"],
                }
            )

    (lib_dir / "index.json").write_text(json.dumps({"version": 1, "clips": clips}, indent=2), encoding="utf-8")
    print(f"Motion library ready at {lib_dir} ({len(clips)} clips indexed)")


if __name__ == "__main__":
    target = Path(os.path.expanduser(os.environ.get("SMITHARNESS_MOTION_DIR", "~/.smitharness/motion_library")))
    build_library(target)
