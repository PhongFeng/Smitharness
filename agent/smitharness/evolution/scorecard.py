from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from smitharness.engines.base import EngineExportResult, EngineVerifyResult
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
    engine: str = "godot"
    aesthetic_review: AestheticReviewResult | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "engine": self.engine,
            "overall_score": round(self.overall_score, 1),
            "passed": self.passed,
            "dimensions": self.dimensions,
        }
        if self.aesthetic_review is not None:
            out["aesthetic_review"] = self.aesthetic_review.to_dict()
        return out


def compute_scorecard(
    *,
    engine_verify: EngineVerifyResult | GodotVerifyResult | None = None,
    engine_export: EngineExportResult | GodotExportResult | None = None,
    godot: GodotVerifyResult | None = None,
    export: GodotExportResult | None = None,
    web_qa: WebQAResult | None,
    art_checks: list[GlbCheckResult],
    audio_checks: list[AudioCheckResult],
    aesthetic_review: AestheticReviewResult | None = None,
    engine_id: str | None = None,
) -> BuildScorecard:
    """Compute a transparent 0-100 quantitative Scorecard for any supported game engine build."""
    verify_res = engine_verify if engine_verify is not None else godot
    export_res = engine_export if engine_export is not None else export
    if verify_res is None or export_res is None:
        raise ValueError("engine_verify/godot and engine_export/export are required")

    resolved_engine = engine_id or getattr(verify_res, "engine", None) or "godot"

    # Weights: Engine check/tests (25), Build package & size (20), Runtime QA (25), 3D PBR assets (15), Audio DSP (15)
    engine_score = 0.0
    if verify_res.import_ok:
        engine_score += 12.5
    if verify_res.tests_ok:
        engine_score += 12.5

    has_deliverables = bool(getattr(export_res, "deliverables", None))
    export_score = 20.0 if export_res.passed else (8.0 if (export_res.zip_path or has_deliverables) else 0.0)

    web_score = 0.0
    if web_qa is not None:
        if web_qa.canvas_found:
            web_score += 7.0
        if web_qa.canvas_non_blank:
            web_score += 10.0
        if not web_qa.console_errors and not web_qa.page_errors:
            web_score += 8.0

    if not art_checks:
        art_score = 15.0  # No custom 3D GLBs yet (e.g. initial starter smoke or 2D game)
    else:
        art_ratio = sum(1 for a in art_checks if a.passed) / len(art_checks)
        art_score = 15.0 * art_ratio

    if not audio_checks:
        audio_score = 15.0
    else:
        audio_ratio = sum(1 for a in audio_checks if a.passed) / len(audio_checks)
        audio_score = 15.0 * audio_ratio

    overall = engine_score + export_score + web_score + art_score + audio_score
    passed = (
        verify_res.passed
        and export_res.passed
        and (web_qa is not None and web_qa.passed)
        and all(a.passed for a in art_checks)
        and all(a.passed for a in audio_checks)
    )

    engine_dim_key = "godot_3d" if resolved_engine == "godot" else f"{resolved_engine}_engine"
    export_dim_key = "native_package" if resolved_engine == "unreal" else "web_export"
    qa_dim_key = "runtime_qa" if resolved_engine == "unreal" else "webgl_qa"
    return BuildScorecard(
        engine=resolved_engine,
        overall_score=overall,
        passed=passed,
        aesthetic_review=aesthetic_review,
        dimensions={
            engine_dim_key: {"score": round(engine_score, 1), "max": 25, "detail": verify_res.to_dict()},
            export_dim_key: {"score": round(export_score, 1), "max": 20, "detail": export_res.to_dict()},
            qa_dim_key: {"score": round(web_score, 1), "max": 25, "detail": web_qa.to_dict() if web_qa else None},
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
