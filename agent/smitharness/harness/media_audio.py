from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

from smitharness.config import AgentConfig
from smitharness.harness.audio_dsp import verify_audio_file
from smitharness.harness.media_lock import acquire_media_lock, env_python
from smitharness.subagents.base import sanitized_env


_ACE_STEP_WORKER = r"""
import json, os, sys
from pathlib import Path

payload = json.loads(sys.argv[1])
vendor = Path(payload["vendor_dir"]) / "ACE-Step-1.5"
sys.path.insert(0, str(vendor))

import soundfile as sf
from acestep.handler import AceStepHandler
from acestep.inference import GenerationConfig, GenerationParams, generate_music

ckpt_dir = str(vendor / "checkpoints")
os.makedirs(ckpt_dir, exist_ok=True)

handler = AceStepHandler()
status, ok = handler.initialize_service(
    project_root=str(vendor),
    config_path=payload.get("model_config") or "acestep-v15-turbo",
    device="auto",
    use_flash_attention=False,
    compile_model=False,
    offload_to_cpu=False,
    use_mlx_dit=True,
)
if not ok:
    # Retry cleanly on CPU/MPS without MLX if needed
    status, ok = handler.initialize_service(
        project_root=str(vendor),
        config_path=payload.get("model_config") or "acestep-v15-turbo",
        device="auto",
        use_flash_attention=False,
        compile_model=False,
        offload_to_cpu=False,
        use_mlx_dit=False,
    )
if not ok:
    raise RuntimeError(f"ACE-Step init failed: {status}")

params = GenerationParams(
    caption=payload["prompt"],
    lyrics="[Instrumental]",
    instrumental=True,
    bpm=int(payload["bpm"]) if payload.get("bpm") else None,
    duration=float(payload["duration"]),
    inference_steps=int(payload.get("steps") or 8),
    seed=int(payload.get("seed") or 42),
    thinking=False,
    enable_normalization=True,
    normalization_db=-1.5,
)
gen_cfg = GenerationConfig(
    batch_size=1,
    use_random_seed=False,
    seeds=[int(payload.get("seed") or 42)],
    audio_format="wav",
)
res = generate_music(handler, None, params, gen_cfg, save_dir=payload["tmp_dir"])
if not res.success or not res.audios:
    raise RuntimeError(f"ACE-Step generation failed: {res.error or res.status_message}")

out_path = res.audios[0].get("path") or ""
if not out_path or not Path(out_path).exists():
    raise RuntimeError(f"ACE-Step did not write audio file: {res.audios[0]}")
print("ACE_STEP_OUT:" + out_path)
"""


_TANGOFLUX_WORKER = r"""
import json, os, sys
from pathlib import Path

payload = json.loads(sys.argv[1])
vendor = Path(payload["vendor_dir"]) / "TangoFlux"
sys.path.insert(0, str(vendor))

import numpy as np
import soundfile as sf
import torch
from tangoflux import TangoFluxInference

seed = int(payload.get("seed") or 42)
torch.manual_seed(seed)
np.random.seed(seed)

device = "mps" if torch.backends.mps.is_available() else "cpu"
model = TangoFluxInference(name="declare-lab/TangoFlux", device=device)
# Force float32 on Apple MPS to prevent NaN / high-frequency static artifacts
if device == "mps":
    model.model.to(torch.float32)
    model.vae.to(torch.float32)

duration = max(0.5, min(float(payload.get("duration") or 3.0), 30.0))
steps = max(15, min(int(payload.get("steps") or 35), 60))
guidance = float(payload.get("guidance") or 4.5)

wave = model.generate(payload["prompt"], steps=steps, duration=duration, guidance_scale=guidance)
arr = wave.detach().cpu().float().numpy()
if arr.ndim == 2:
    # (channels, samples) -> (samples, channels)
    arr = arr.T
arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)
out_wav = Path(payload["raw_out"])
out_wav.parent.mkdir(parents=True, exist_ok=True)
sf.write(str(out_wav), arr, 44100, subtype="PCM_16")
print("TANGOFLUX_OUT:" + str(out_wav))
"""


def _trim_silence(samples: np.ndarray, sr: int, threshold_db: float = -42.0, pad_ms: float = 25.0) -> np.ndarray:
    mono = np.mean(np.abs(samples), axis=1)
    peak = float(np.max(mono)) if mono.size else 0.0
    if peak < 1e-6:
        return samples
    thresh = peak * (10.0 ** (threshold_db / 20.0))
    idx = np.where(mono >= thresh)[0]
    if idx.size == 0:
        return samples
    pad = int(sr * (pad_ms / 1000.0))
    start = max(0, int(idx[0]) - pad)
    end = min(samples.shape[0], int(idx[-1]) + pad)
    return samples[start:end]


def _make_seamless_loop(samples: np.ndarray, sr: int, crossfade_sec: float = 0.8) -> np.ndarray:
    """Equal-power tail-to-head overlap-add crossfade for click-free looping game music."""
    n = samples.shape[0]
    xf = min(int(sr * crossfade_sec), n // 4)
    if xf < 64:
        return samples
    body = samples[: n - xf].copy()
    tail = samples[n - xf :]
    t = np.linspace(0.0, 1.0, xf, endpoint=False)[:, None]
    fade_in = np.sin(t * math.pi * 0.5)
    fade_out = np.cos(t * math.pi * 0.5)
    body[:xf] = body[:xf] * fade_in + tail * fade_out
    return body


def _extract_loop_body(samples: np.ndarray, sr: int, target_sec: float | None = None, crossfade_sec: float = 1.0) -> np.ndarray:
    """Slice active continuous music body (skipping intro/outro fadeouts) and apply equal-power loop crossfade."""
    trimmed = _trim_silence(samples, sr, threshold_db=-30.0, pad_ms=10.0)
    if trimmed.shape[0] < int(sr * 2.5):
        trimmed = samples
    # Drop subtle fade-in/out shoulders (up to 1.2s each) when extra runway exists
    if target_sec is not None and trimmed.shape[0] > int(sr * (target_sec + crossfade_sec + 1.5)):
        want = int(sr * (target_sec + crossfade_sec))
        start = max(0, (trimmed.shape[0] - want) // 2)
        trimmed = trimmed[start : start + want]
    elif trimmed.shape[0] > int(sr * 6.0):
        margin = int(sr * 0.75)
        trimmed = trimmed[margin : trimmed.shape[0] - margin]
    return _make_seamless_loop(trimmed, sr, crossfade_sec=crossfade_sec)


def master_audio_file(
    raw_path: Path,
    out_path: Path,
    *,
    target_rms_dbfs: float = -16.0,
    peak_ceiling_dbfs: float = -1.2,
    loop: bool = False,
    target_loop_sec: float | None = None,
    trim_silence: bool = True,
    fade_in_ms: float = 12.0,
    fade_out_ms: float = 25.0,
    mono: bool = False,
    mirror_to: Path | None = None,
    preview_png: Path | None = None,
) -> dict[str, Any]:
    """Deterministic mastering stage: DC removal, trim/loop, loudness normalization, peak limit, OGG/WAV write."""
    import soundfile as sf  # type: ignore

    data, sr = sf.read(str(raw_path), dtype="float64", always_2d=True)
    # Remove DC offset per channel
    data = data - np.mean(data, axis=0, keepdims=True)
    if mono and data.shape[1] > 1:
        data = np.mean(data, axis=1, keepdims=True)
    if loop:
        data = _extract_loop_body(data, sr, target_sec=target_loop_sec, crossfade_sec=1.0)
    elif trim_silence:
        data = _trim_silence(data, sr)
    if not loop:
        fi = min(int(sr * (fade_in_ms / 1000.0)), data.shape[0] // 4)
        fo = min(int(sr * (fade_out_ms / 1000.0)), data.shape[0] // 4)
        if fi > 1:
            data[:fi] *= np.linspace(0.0, 1.0, fi)[:, None]
        if fo > 1:
            data[-fo:] *= np.linspace(1.0, 0.0, fo)[:, None]

    # Loudness normalize + soft peak ceiling
    rms = float(np.sqrt(np.mean(data * data))) if data.size else 0.0
    if rms > 1e-7:
        target_rms = 10.0 ** (target_rms_dbfs / 20.0)
        gain = target_rms / rms
        data = data * gain
    peak = float(np.max(np.abs(data))) if data.size else 0.0
    ceiling = 10.0 ** (peak_ceiling_dbfs / 20.0)
    if peak > ceiling and peak > 1e-7:
        data = data * (ceiling / peak)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    ext = out_path.suffix.lower()
    if ext == ".ogg":
        sf.write(str(out_path), data.astype(np.float32), sr, format="OGG", subtype="VORBIS")
    else:
        sf.write(str(out_path), data.astype(np.float32), sr, format="WAV", subtype="PCM_16")

    if mirror_to is not None:
        mirror_to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(out_path, mirror_to)

    check = verify_audio_file(out_path, preview_out=preview_png)
    return check.to_dict()


def generate_music(
    cfg: AgentConfig,
    *,
    prompt: str,
    out_path: Path,
    bpm: int = 120,
    duration: float = 20.0,
    seed: int = 42,
    steps: int = 8,
    loop: bool = True,
    mirror_to: Path | None = None,
    preview_png: Path | None = None,
    timeout_sec: int = 900,
) -> dict[str, Any]:
    """Generate adaptive game BGM locally using ACE-Step 1.5 in an isolated ephemeral subprocess."""
    py = env_python(cfg.media.music_env)
    if not py.exists():
        raise RuntimeError(f"ACE-Step environment not installed at {py}. Run deploy/install-media-engines.sh")
    with acquire_media_lock(cfg.media.lock_file):
        with tempfile.TemporaryDirectory(prefix="sh-acestep-") as td:
            gen_duration = float(duration) + (5.0 if loop else 0.0)
            loop_prompt = (
                f"{prompt}, continuous steady energy throughout, seamless loopable groove, no fade out"
                if loop
                else prompt
            )
            payload = {
                "vendor_dir": os.path.expanduser(cfg.media.vendor_dir),
                "prompt": loop_prompt,
                "bpm": bpm,
                "duration": gen_duration,
                "seed": seed,
                "steps": steps,
                "tmp_dir": td,
            }
            env = sanitized_env({"PYTORCH_ENABLE_MPS_FALLBACK": "1", "HF_HUB_DISABLE_XET": "1"})
            proc = subprocess.run(
                [str(py), "-c", _ACE_STEP_WORKER, json.dumps(payload)],
                capture_output=True,
                text=True,
                timeout=timeout_sec,
                env=env,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"ACE-Step worker failed (rc={proc.returncode}): {(proc.stderr or proc.stdout)[-800:]}")
            raw_file = ""
            for line in proc.stdout.splitlines():
                if line.startswith("ACE_STEP_OUT:"):
                    raw_file = line.split("ACE_STEP_OUT:", 1)[1].strip()
            if not raw_file or not Path(raw_file).exists():
                raise RuntimeError(f"ACE-Step produced no output path. stdout={proc.stdout[-400:]}")

            return master_audio_file(
                Path(raw_file),
                out_path,
                target_rms_dbfs=-16.0,
                peak_ceiling_dbfs=-1.2,
                loop=loop,
                target_loop_sec=float(duration) if loop else None,
                trim_silence=False,
                mirror_to=mirror_to,
                preview_png=preview_png,
            )


def generate_sfx(
    cfg: AgentConfig,
    *,
    prompt: str,
    out_path: Path,
    duration: float = 2.5,
    seed: int = 42,
    steps: int = 35,
    guidance: float = 4.5,
    mono: bool = True,
    mirror_to: Path | None = None,
    preview_png: Path | None = None,
    timeout_sec: int = 900,
) -> dict[str, Any]:
    """Generate realistic Foley / game SFX locally using TangoFlux 515M (MPS float32) in an isolated subprocess."""
    py = env_python(cfg.media.sfx_env)
    if not py.exists():
        raise RuntimeError(f"TangoFlux environment not installed at {py}. Run deploy/install-media-engines.sh")
    with acquire_media_lock(cfg.media.lock_file):
        with tempfile.TemporaryDirectory(prefix="sh-tangoflux-") as td:
            raw_wav = Path(td) / "raw.wav"
            payload = {
                "vendor_dir": os.path.expanduser(cfg.media.vendor_dir),
                "prompt": prompt,
                "duration": duration,
                "seed": seed,
                "steps": steps,
                "guidance": guidance,
                "raw_out": str(raw_wav),
            }
            env = sanitized_env({"PYTORCH_ENABLE_MPS_FALLBACK": "1", "HF_HUB_DISABLE_XET": "1"})
            proc = subprocess.run(
                [str(py), "-c", _TANGOFLUX_WORKER, json.dumps(payload)],
                capture_output=True,
                text=True,
                timeout=timeout_sec,
                env=env,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"TangoFlux worker failed (rc={proc.returncode}): {(proc.stderr or proc.stdout)[-800:]}")
            if not raw_wav.exists():
                raise RuntimeError(f"TangoFlux produced no raw wav. stdout={proc.stdout[-400:]}")

            return master_audio_file(
                raw_wav,
                out_path,
                target_rms_dbfs=-14.0,
                peak_ceiling_dbfs=-1.0,
                loop=False,
                trim_silence=True,
                mono=mono,
                mirror_to=mirror_to,
                preview_png=preview_png,
            )
