from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from smitharness.evolution.critic import AestheticReviewResult
from smitharness.harness.audio_dsp import AudioCheckResult
from smitharness.harness.blender_pbr import GlbCheckResult
from smitharness.harness.godot_3d import GodotExportResult, GodotVerifyResult
from smitharness.harness.web_qa import WebQAResult


@dataclass
class BuildScorecard:
    overall_score: float
    passed: bool
    dimensions: dict[str, Any]
    aesthetic_review: AestheticReviewResult | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "overall_score": round(self.overall_score, 1),
            "passed": self.passed,
            "dimensions": self.dimensions,
        }
        if self.aesthetic_review is not None:
            out["aesthetic_review"] = self.aesthetic_review.to_dict()
        return out


def compute_scorecard(
    *,
    godot: GodotVerifyResult,
    export: GodotExportResult,
    web_qa: WebQAResult | None,
    art_checks: list[GlbCheckResult],
    audio_checks: list[AudioCheckResult],
    aesthetic_review: AestheticReviewResult | None = None,
) -> BuildScorecard:
    """Compute a transparent 0-100 quantitative Scorecard for a Godot 3D Web build."""
    # Weights: Godot check/tests (25), Web export & size (20), Chrome WebGL QA (25), Blender PBR (15), Audio DSP (15)
    godot_score = 0.0
    if godot.import_ok:
        godot_score += 12.5
    if godot.tests_ok:
        godot_score += 12.5

    export_score = 20.0 if export.passed else (8.0 if export.zip_path else 0.0)

    web_score = 0.0
    if web_qa is not None:
        if web_qa.canvas_found:
            web_score += 7.0
        if web_qa.canvas_non_blank:
            web_score += 10.0
        if not web_qa.console_errors and not web_qa.page_errors:
            web_score += 8.0

    if not art_checks:
        art_score = 15.0  # No custom 3D GLBs yet (e.g. initial starter smoke)
    else:
        art_ratio = sum(1 for a in art_checks if a.passed) / len(art_checks)
        art_score = 15.0 * art_ratio

    if not audio_checks:
        audio_score = 15.0
    else:
        audio_ratio = sum(1 for a in audio_checks if a.passed) / len(audio_checks)
        audio_score = 15.0 * audio_ratio

    overall = godot_score + export_score + web_score + art_score + audio_score
    passed = godot.passed and export.passed and (web_qa is not None and web_qa.passed) and all(a.passed for a in art_checks) and all(a.passed for a in audio_checks)

    return BuildScorecard(
        overall_score=overall,
        passed=passed,
        aesthetic_review=aesthetic_review,
        dimensions={
            "godot_3d": {"score": round(godot_score, 1), "max": 25, "detail": godot.to_dict()},
            "web_export": {"score": round(export_score, 1), "max": 20, "detail": export.to_dict()},
            "webgl_qa": {"score": round(web_score, 1), "max": 25, "detail": web_qa.to_dict() if web_qa else None},
            "blender_pbr": {
                "score": round(art_score, 1),
                "max": 15,
                "count": len(art_checks),
                "passed_count": sum(1 for a in art_checks if a.passed),
                "items": [a.to_dict() for a in art_checks],
            },
            "audio_dsp": {
                "score": round(audio_score, 1),
                "max": 15,
                "count": len(audio_checks),
                "passed_count": sum(1 for a in audio_checks if a.passed),
                "items": [a.to_dict() for a in audio_checks],
            },
        },
    )
