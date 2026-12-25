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
    dynamic_range_db: float = 0.0
    spectral_centroid_hz: float = 0.0
    game_synced: bool | None = None
    preview_png: str = ""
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
            "dynamic_range_db": round(self.dynamic_range_db, 2),
            "spectral_centroid_hz": round(self.spectral_centroid_hz, 1),
            "game_synced": self.game_synced,
            "preview_png": self.preview_png,
            "issues": self.issues,
        }


def _load_audio_samples(audio_path: Path) -> tuple[np.ndarray, int, int]:
    """Load WAV or OGG audio into float64 array shape (n_frames, channels) in [-1, 1]."""
    suffix = audio_path.suffix.lower()
    if suffix == ".wav":
        try:
            with wave.open(str(audio_path), "rb") as wf:
                channels = wf.getnchannels()
                sampwidth = wf.getsampwidth()
                sr = wf.getframerate()
                nframes = wf.getnframes()
                raw = wf.readframes(nframes)
            if sr <= 0 or nframes <= 0:
                raise ValueError("empty wav audio")
            if sampwidth == 2:
                samples = np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768.0
            elif sampwidth == 1:
                samples = (np.frombuffer(raw, dtype=np.uint8).astype(np.float64) - 128.0) / 128.0
            elif sampwidth == 4:
                samples = np.frombuffer(raw, dtype=np.int32).astype(np.float64) / 2147483648.0
            else:
                raise ValueError(f"unsupported sample width {sampwidth}")
            if channels > 1:
                samples = samples.reshape(-1, channels)
            else:
                samples = samples.reshape(-1, 1)
            return samples, sr, channels
        except wave.Error:
            pass  # Fall back to soundfile for float/extensible WAV

    try:
        import soundfile as sf  # type: ignore
    except ImportError as exc:
        raise RuntimeError(f"soundfile required to read {suffix} audio: {exc}") from exc

    data, sr = sf.read(str(audio_path), dtype="float64", always_2d=True)
    if data.size == 0 or sr <= 0:
        raise ValueError(f"empty {suffix} audio")
    return data, int(sr), int(data.shape[1])


def _render_audio_spectrogram(mono: np.ndarray, sr: int, out_png: Path) -> bool:
    """Render a compact 640x240 waveform + log-spectrogram PNG for multimodal QA & Console."""
    try:
        from PIL import Image
        from scipy import signal

        out_png.parent.mkdir(parents=True, exist_ok=True)
        w, h = 640, 240
        wave_h = 72
        spec_h = h - wave_h

        canvas = np.zeros((h, w, 3), dtype=np.uint8)
        canvas[:, :, :] = (11, 13, 18)

        # Top strip: peak-envelope waveform
        chunks = np.array_split(mono, w)
        mid = wave_h // 2
        for x, ch in enumerate(chunks):
            if ch.size == 0:
                continue
            lo = float(np.min(ch))
            hi = float(np.max(ch))
            y0 = max(2, min(wave_h - 3, int(mid - hi * (mid - 4))))
            y1 = max(2, min(wave_h - 3, int(mid - lo * (mid - 4))))
            if y0 > y1:
                y0, y1 = y1, y0
            canvas[y0 : y1 + 1, x] = (56, 189, 248)  # sky cyan
        canvas[wave_h - 1, :] = (38, 42, 54)

        # Bottom strip: log-power spectrogram (0..12 kHz)
        nperseg = min(1024, max(64, int(2 ** math.floor(math.log2(max(64, mono.size // 4))))))
        freqs, _, sxx = signal.spectrogram(mono, fs=sr, nperseg=nperseg, noverlap=nperseg // 2)
        freq_mask = freqs <= min(12000.0, sr * 0.5)
        sxx = sxx[freq_mask, :]
        if sxx.size > 0:
            db = 10.0 * np.log10(np.maximum(sxx, 1e-12))
            hi_db = float(np.percentile(db, 99.5))
            lo_db = hi_db - 65.0
            norm = np.clip((db - lo_db) / max(hi_db - lo_db, 1.0), 0.0, 1.0)
            norm = np.flipud(norm)  # high freq on top
            # Magma-like warm amber palette
            r = np.clip(norm * 255.0 * 1.45, 0, 255).astype(np.uint8)
            g = np.clip((norm ** 1.6) * 235.0, 0, 255).astype(np.uint8)
            b = np.clip(np.sin(norm * math.pi) * 140.0 + 18.0, 0, 255).astype(np.uint8)
            spec_rgb = np.stack([r, g, b], axis=-1)
            spec_img = Image.fromarray(spec_rgb, mode="RGB").resize((w, spec_h), Image.Resampling.BILINEAR)
            canvas[wave_h:, :, :] = np.asarray(spec_img, dtype=np.uint8)

        Image.fromarray(canvas, mode="RGB").save(out_png, format="PNG")
        return True
    except Exception:
        return False


def verify_audio_file(
    audio_path: Path,
    *,
    min_duration_sec: float = 0.03,
    max_peak_dbfs: float = -0.3,
    min_rms_dbfs: float = -45.0,
    preview_out: Path | None = None,
) -> AudioCheckResult:
    """Validate WAV/OGG game audio for duration, silence, sample rate, dynamics, and zero clipping."""
    issues: list[str] = []
    try:
        samples, sr, channels = _load_audio_samples(audio_path)
    except Exception as exc:
        return AudioCheckResult(path=str(audio_path), passed=False, issues=[f"unreadable audio: {exc}"])

    nframes = int(samples.shape[0])
    duration = nframes / float(sr)
    mono = np.mean(samples, axis=1)

    peak = float(np.max(np.abs(samples))) if samples.size else 0.0
    rms = float(np.sqrt(np.mean(samples * samples))) if samples.size else 0.0
    peak_dbfs = 20.0 * math.log10(max(peak, 1e-9))
    rms_dbfs = 20.0 * math.log10(max(rms, 1e-9))
    dynamic_range = max(0.0, peak_dbfs - rms_dbfs)

    # Objective timbral richness metric: spectral centroid (Hz)
    centroid_hz = 0.0
    if mono.size >= 256:
        seg = mono[: min(mono.size, sr * 10)]
        mag = np.abs(np.fft.rfft(seg))
        freqs = np.fft.rfftfreq(seg.size, d=1.0 / sr)
        denom = float(np.sum(mag))
        if denom > 1e-9:
            centroid_hz = float(np.sum(freqs * mag) / denom)

    if duration < min_duration_sec:
        issues.append(f"duration {duration:.3f}s below minimum {min_duration_sec}s")
    if sr not in (22050, 24000, 32000, 44100, 48000):
        issues.append(f"non-standard sample rate {sr}Hz (use 44100 or 48000)")
    if rms_dbfs < min_rms_dbfs:
        issues.append(f"audio nearly silent (RMS {rms_dbfs:.1f} dBFS < {min_rms_dbfs} dBFS)")
    if peak_dbfs > max_peak_dbfs:
        issues.append(f"audio clipping risk (peak {peak_dbfs:.2f} dBFS > {max_peak_dbfs} dBFS)")

    preview_str = ""
    if preview_out is not None and _render_audio_spectrogram(mono, sr, preview_out):
        preview_str = str(preview_out)

    return AudioCheckResult(
        path=str(audio_path),
        passed=len(issues) == 0,
        duration_sec=duration,
        sample_rate=sr,
        channels=channels,
        rms_dbfs=rms_dbfs,
        peak_dbfs=peak_dbfs,
        dynamic_range_db=dynamic_range,
        spectral_centroid_hz=centroid_hz,
        preview_png=preview_str,
        issues=issues,
    )


# Backward-compatible alias
verify_wav_file = verify_audio_file


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_audio_directory(
    repo_dir: Path,
    *,
    require_game_sync: bool = True,
    render_previews: bool = True,
) -> list[AudioCheckResult]:
    results: list[AudioCheckResult] = []
    exports_dir = repo_dir / "audio" / "exports"
    previews_dir = repo_dir / "audio" / "previews"
    game_audio_dir = repo_dir / "game" / "assets" / "audio"
    check_sync = require_game_sync and (repo_dir / "game" / "project.godot").exists()
    if not exports_dir.exists():
        return results

    files = sorted(
        [p for p in exports_dir.rglob("*") if p.is_file() and p.suffix.lower() in (".wav", ".ogg")]
    )
    for clip in files:
        preview_path = (previews_dir / f"{clip.stem}.png") if render_previews else None
        res = verify_audio_file(clip, preview_out=preview_path)
        if preview_path and preview_path.exists():
            res.preview_png = str(preview_path.relative_to(repo_dir).as_posix())
        if check_sync:
            rel = clip.relative_to(exports_dir)
            mirrored = game_audio_dir / rel
            if not mirrored.exists():
                res.game_synced = False
                res.issues.append(f"Exported audio not synced to game/assets/audio/{rel.as_posix()}")
                res.passed = False
            elif _sha256_file(clip) != _sha256_file(mirrored):
                res.game_synced = False
                res.issues.append(f"Stale copy at game/assets/audio/{rel.as_posix()} (SHA-256 differs from audio/exports)")
                res.passed = False
            else:
                res.game_synced = True
            # Validate Godot .import loop flags so one-shot SFX never loop forever and looping BGM loops cleanly
            imp_file = Path(str(mirrored) + ".import")
            if imp_file.exists():
                imp_text = imp_file.read_text(encoding="utf-8", errors="ignore")
                low_name = mirrored.name.lower()
                if low_name.startswith("sfx_") and mirrored.suffix.lower() == ".wav":
                    for ln in imp_text.splitlines():
                        s = ln.strip()
                        if s.startswith("edit/loop_mode="):
                            mode = s.split("=", 1)[1].strip()
                            if mode in ("2", "3", "4"):
                                res.issues.append(f"One-shot SFX {mirrored.name}.import has looping enabled (edit/loop_mode={mode}; must be 1/Disabled)")
                                res.passed = False
                elif low_name.startswith("bgm_") and mirrored.suffix.lower() == ".ogg":
                    for ln in imp_text.splitlines():
                        s = ln.strip()
                        if s == "loop=false":
                            res.issues.append(f"Looping BGM {mirrored.name}.import has loop=false (must be loop=true)")
                            res.passed = False
        results.append(res)
    return results
