from __future__ import annotations

import contextlib
import os
import shutil
from pathlib import Path
from typing import Iterator

from smitharness.config import AgentConfig


def env_python(env_dir: str | Path) -> Path:
    p = Path(os.path.expanduser(str(env_dir)))
    return p / "bin" / "python"


@contextlib.contextmanager
def acquire_media_lock(lock_path: str | Path) -> Iterator[None]:
    """Serialize heavy local Apple Silicon ML model subprocesses so only 1 model occupies unified RAM at a time."""
    lp = Path(os.path.expanduser(str(lock_path)))
    lp.parent.mkdir(parents=True, exist_ok=True)
    fh = lp.open("a+", encoding="utf-8")
    try:
        try:
            import fcntl

            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        except ImportError:
            pass  # Windows unit tests
        yield
    finally:
        try:
            import fcntl

            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except ImportError:
            pass
        fh.close()


def probe_media_engines(cfg: AgentConfig) -> dict[str, bool]:
    """Report which local isolated AI media engines & motion libraries are installed on this compute node."""
    vendor = Path(os.path.expanduser(cfg.media.vendor_dir))
    motion_dir = Path(os.path.expanduser(cfg.media.motion_library_dir))
    soundfile_ok = False
    try:
        import soundfile as sf  # type: ignore

        soundfile_ok = "OGG" in sf.available_formats()
    except Exception:
        soundfile_ok = False

    return {
        "ace_step": env_python(cfg.media.music_env).exists() and (vendor / "ACE-Step-1.5").exists(),
        "tangoflux": env_python(cfg.media.sfx_env).exists() and (vendor / "TangoFlux").exists(),
        "mflux": env_python(cfg.media.gen3d_env).exists(),
        "hunyuan3d_mlx": env_python(cfg.media.gen3d_env).exists() and (vendor / "Hunyuan3D-2.1-mlx").exists(),
        "motion_library": (motion_dir / "index.json").exists(),
        "ogg_audio": soundfile_ok or bool(shutil.which("ffmpeg")),
    }
