from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from smitharness.harness.audio_dsp import AudioCheckResult
from smitharness.harness.blender_pbr import GlbCheckResult
from smitharness.harness.web_qa import WebQAResult
from smitharness.kernel.brain import Brain


CRITIC_SYSTEM_PROMPT = """You are Smitharness's independent Multimodal Art, Animation & Audio Director (Aesthetic Critic).
Your job is to rigorously evaluate actual rendered build artifacts inside the workspace — NEVER give polite inflated scores.
Inspect the provided image paths (live gameplay screenshots, optional collider wireframe debug overlays, 3D asset 4-angle turntables, 8-frame animation contact sheets, and audio waveform/spectrogram PNGs) along with objective audio metrics (RMS, dynamic range, spectral centroid).
Grade strictly across 4 dimensions (0-25 each, total 0-100, passing threshold >= 75):
- visual_world (0-25): terrain silhouettes, lighting/atmosphere, PBR material richness (penalize blocky primitives or flat untextured plastic).
- character_motion (0-25): inspect 8-frame animation contact sheets closely for biomechanics, torso/limb flow, ground/prop contact, zero awkward stiff limbs.
- audio_quality (0-25): evaluate spectrogram harmonic richness, dynamic range, absence of harsh robotic single-tone sine artifacts or flat noise, and loop cleanliness.
- ui_clarity (0-25): readability, visual hierarchy, contrast, zero overlap/clipping across HUD and menus.
Output STRICT JSON:
{
  "overall_score": 82.0,
  "passed": true,
  "summary": "2-sentence honest director critique highlighting strengths and top visual/motion/audio gaps",
  "dimensions": {
    "visual_world": {"score": 20, "max": 25, "notes": "..."},
    "character_motion": {"score": 20, "max": 25, "notes": "..."},
    "audio_quality": {"score": 21, "max": 25, "notes": "..."},
    "ui_clarity": {"score": 21, "max": 25, "notes": "..."}
  },
  "defects": [
    {
      "discipline": "blender_3d | audio | ui | engine_dev",
      "severity": "high | medium | low",
      "asset": "exact filename or stage screenshot",
      "issue": "specific observable aesthetic defect",
      "fix": "concrete actionable fix for next iteration"
    }
  ]
}"""


@dataclass
class AestheticReviewResult:
    enabled: bool = False
    skipped_reason: str = ""
    overall_score: float = 0.0
    passed: bool = True
    summary: str = ""
    dimensions: dict[str, Any] = field(default_factory=dict)
    defects: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "skipped_reason": self.skipped_reason,
            "overall_score": round(self.overall_score, 1),
            "passed": self.passed,
            "summary": self.summary,
            "dimensions": self.dimensions,
            "defects": self.defects[:12],
        }


def parse_aesthetic_review(raw: dict[str, Any], pass_threshold: float = 75.0) -> AestheticReviewResult:
    dims = raw.get("dimensions") if isinstance(raw.get("dimensions"), dict) else {}
    total = 0.0
    clean_dims: dict[str, Any] = {}
    for key in ("visual_world", "character_motion", "audio_quality", "ui_clarity"):
        d = dims.get(key) if isinstance(dims.get(key), dict) else {}
        sc = max(0.0, min(25.0, float(d.get("score") or 0.0)))
        total += sc
        clean_dims[key] = {"score": round(sc, 1), "max": 25, "notes": str(d.get("notes") or "")}
    overall = float(raw.get("overall_score") if raw.get("overall_score") is not None else total)
    if dims:
        overall = total
    overall = max(0.0, min(100.0, overall))
    defects = [d for d in (raw.get("defects") or []) if isinstance(d, dict) and d.get("issue")]
    return AestheticReviewResult(
        enabled=True,
        overall_score=overall,
        passed=overall >= pass_threshold,
        summary=str(raw.get("summary") or "").strip(),
        dimensions=clean_dims,
        defects=defects,
    )


def run_multimodal_aesthetic_critic(
    brain: Brain,
    *,
    repo_dir: Path,
    project_name: str,
    web_qa: WebQAResult | None,
    art_checks: list[GlbCheckResult],
    audio_checks: list[AudioCheckResult],
    preferred_agent: str = "codex",
    emit: Callable[[str, str], None] | None = None,
) -> AestheticReviewResult:
    """Run an independent read-only multimodal aesthetic critique over build screenshots, 8-frame sheets, and audio spectrograms."""
    shot_paths = [str(p) for p in (web_qa.screenshots if web_qa else [])[:8]]
    turntables = [str(repo_dir / c.preview_png) for c in art_checks if c.preview_png][:6]
    anim_sheets = [
        str(repo_dir / rel)
        for c in art_checks
        for rel in (c.animation_sheets or {}).values()
    ][:6]
    audio_specs = [
        {
            "file": Path(a.path).name,
            "duration_sec": round(a.duration_sec, 2),
            "rms_dbfs": round(a.rms_dbfs, 1),
            "dynamic_range_db": round(a.dynamic_range_db, 1),
            "spectral_centroid_hz": round(a.spectral_centroid_hz, 0),
            "spectrogram_png": str(repo_dir / a.preview_png) if a.preview_png else "",
        }
        for a in audio_checks[:12]
    ]

    if not shot_paths and not turntables and not anim_sheets:
        return AestheticReviewResult(enabled=False, skipped_reason="no visual artifacts to critique")

    user_prompt = (
        f"Game: {project_name}\n"
        f"Inspect the following visual & audio evidence files inside this workspace (use image inspection / file reading where supported):\n\n"
        f"1. Live Chrome WebGL Gameplay Screenshots:\n{json.dumps(shot_paths, indent=2)}\n\n"
        f"2. 3D Asset 4-Angle Turntables:\n{json.dumps(turntables, indent=2)}\n\n"
        f"3. 8-Frame Animation Contact Sheets (top row 3/4 view, bottom row side view):\n{json.dumps(anim_sheets, indent=2)}\n\n"
        f"4. Audio Objective Metrics & Spectrogram PNGs:\n{json.dumps(audio_specs, indent=2)}\n\n"
        "Return strict JSON matching the rubric."
    )
    try:
        raw = brain.complete_json(
            cwd=repo_dir,
            system_prompt=CRITIC_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            preferred_agent=preferred_agent,
            emit=emit,
        )
        return parse_aesthetic_review(raw)
    except Exception as exc:
        # Never fail a passing engineering build purely because of LLM critic quota/timeout
        return AestheticReviewResult(enabled=False, skipped_reason=f"critic_skipped: {str(exc)[:180]}")
