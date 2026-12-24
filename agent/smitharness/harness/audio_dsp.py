from __future__ import annotations

import hashlib
import math
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np


@dataclass
class AudioCheckResult:
    path: str
    passed: bool
    duration_sec: float = 0.0
    sample_rate: int = 0
    channels: int = 0
    rms_dbfs: float = -120.0
    peak_dbfs: float = -120.0
    game_synced: bool | None = None
    issues: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "passed": self.passed,
            "duration_sec": round(self.duration_sec, 3),
            "sample_rate": self.sample_rate,
            "channels": self.channels,
            "rms_dbfs": round(self.rms_dbfs, 2),
            "peak_dbfs": round(self.peak_dbfs, 2),
            "game_synced": self.game_synced,
            "issues": self.issues,
        }


def verify_wav_file(
    wav_path: Path,
    *,
    min_duration_sec: float = 0.03,
    max_peak_dbfs: float = -0.3,
    min_rms_dbfs: float = -45.0,
) -> AudioCheckResult:
    """Validate procedural WAV audio for duration, silence, sample rate, and zero clipping."""
    issues: list[str] = []
    try:
        with wave.open(str(wav_path), "rb") as wf:
            channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            sr = wf.getframerate()
            nframes = wf.getnframes()
            raw = wf.readframes(nframes)
    except Exception as exc:
        return AudioCheckResult(path=str(wav_path), passed=False, issues=[f"unreadable wav: {exc}"])

    if sr <= 0 or nframes <= 0:
        return AudioCheckResult(path=str(wav_path), passed=False, issues=["empty wav audio"])

    duration = nframes / float(sr)
    if sampwidth == 2:
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768.0
    elif sampwidth == 1:
        samples = (np.frombuffer(raw, dtype=np.uint8).astype(np.float64) - 128.0) / 128.0
    elif sampwidth == 4:
        samples = np.frombuffer(raw, dtype=np.int32).astype(np.float64) / 2147483648.0
    else:
        return AudioCheckResult(path=str(wav_path), passed=False, issues=[f"unsupported sample width {sampwidth}"])

    peak = float(np.max(np.abs(samples))) if samples.size else 0.0
    rms = float(np.sqrt(np.mean(samples * samples))) if samples.size else 0.0
    peak_dbfs = 20.0 * math.log10(max(peak, 1e-9))
    rms_dbfs = 20.0 * math.log10(max(rms, 1e-9))

    if duration < min_duration_sec:
        issues.append(f"duration {duration:.3f}s below minimum {min_duration_sec}s")
    if sr not in (22050, 44100, 48000):
        issues.append(f"non-standard sample rate {sr}Hz (use 44100 or 48000)")
    if rms_dbfs < min_rms_dbfs:
        issues.append(f"audio nearly silent (RMS {rms_dbfs:.1f} dBFS < {min_rms_dbfs} dBFS)")
    if peak_dbfs > max_peak_dbfs:
        issues.append(f"audio clipping risk (peak {peak_dbfs:.2f} dBFS > {max_peak_dbfs} dBFS)")

    return AudioCheckResult(
        path=str(wav_path),
        passed=len(issues) == 0,
        duration_sec=duration,
        sample_rate=sr,
        channels=channels,
        rms_dbfs=rms_dbfs,
        peak_dbfs=peak_dbfs,
        issues=issues,
    )


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_audio_directory(repo_dir: Path, *, require_game_sync: bool = True) -> list[AudioCheckResult]:
    results: list[AudioCheckResult] = []
    exports_dir = repo_dir / "audio" / "exports"
    game_audio_dir = repo_dir / "game" / "assets" / "audio"
    check_sync = require_game_sync and (repo_dir / "game" / "project.godot").exists()
    if not exports_dir.exists():
        return results
    for wav in sorted(exports_dir.rglob("*.wav")):
        res = verify_wav_file(wav)
        if check_sync:
            rel = wav.relative_to(exports_dir)
            mirrored = game_audio_dir / rel
            if not mirrored.exists():
                res.game_synced = False
                res.issues.append(f"Exported WAV not synced to game/assets/audio/{rel.as_posix()}")
                res.passed = False
            elif _sha256_file(wav) != _sha256_file(mirrored):
                res.game_synced = False
                res.issues.append(f"Stale copy at game/assets/audio/{rel.as_posix()} (SHA-256 differs from audio/exports)")
                res.passed = False
            else:
                res.game_synced = True
        results.append(res)
    return results
