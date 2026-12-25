---
name: procedural-audio
version: 2
description: Local Apple Silicon AI audio generation (ACE-Step 1.5 looping BGM + TangoFlux realistic Foley SFX) with deterministic LUFS/peak mastering, OGG/WAV dual-format support, and spectrogram QA.
---

# AI Multimodal Audio Production & DSP Mastering Skill

## When to Use
Use whenever creating or upgrading game music (BGM), ambient soundscapes, Foley sound effects (SFX), or UI audio cues.

## Tiered Production Policy (NEVER ship robotic raw sine-wave BGM/Foley when local AI models are ready!)
Check available local engines first:
```bash
smitharness-media status
```

### 1. Adaptive Background Music (BGM) -> Local `ACE-Step 1.5` (`.ogg` Vorbis)
- Use `smitharness-media audio-music` for all musical BGM tracks (broadcast-grade instrumental tracks with exact BPM, seamless equal-power loop crossfade, `-16 dBFS` RMS / `-1.2 dBFS` peak mastering, compact `.ogg` ~500 KB per 20s):
  ```bash
  smitharness-media audio-music \
    --prompt "sunlit tropical coastal acoustic marimba and breezy chill synth groove, upbeat athletic sports game soundtrack, crisp percussion, instrumental" \
    --bpm 108 --duration 20 --seed 101 \
    --out audio/exports/bgm_swim.ogg \
    --mirror game/assets/audio/bgm_swim.ogg
  ```
- Keep WebGL bundle compact: prefer `.ogg` (`AudioStreamOggVorbis` loads natively in Godot 4.8!) for all looping BGM tracks.

### 2. Realistic Foley & Environment SFX -> Local `TangoFlux` 515M (`.wav` PCM 16-bit)
- Use `smitharness-media audio-sfx` for all physical/world sound effects (ocean water splash, bicycle freehub & wind draft, running footsteps, cheering crowd, starting airhorn, energy drink/bottle, victory brass fanfare):
  ```bash
  smitharness-media audio-sfx \
    --prompt "crisp realistic ocean water freestyle swimming arm splash, clean close recording, no background music" \
    --duration 1.8 --seed 201 \
    --out audio/exports/sfx_swim_stroke.wav \
    --mirror game/assets/audio/sfx_swim_stroke.wav
  ```
- Only tiny synthetic UI ticks/beeps (e.g. countdown beep or QTE click) should use pure Python DSP if desired; even those benefit from subtle warm acoustic layering.

### 3. Reproducibility & Manifest
- Save a reproducible shell/Python driver script at `audio/scripts/generate_audio.py` recording exact `smitharness-media` prompts, seeds, BPMs, and durations.
- Record every clip in `audio/manifest.yaml` (engine, prompt, seed, format, duration, bus, RMS/Peak).
- Mirror every file byte-identically from `audio/exports/` into `game/assets/audio/`.

### 4. Godot 4 Single-Threaded WebGL Audio Golden Rules (CRITICAL!)
- **NEVER force `AudioServer.PLAYBACK_TYPE_STREAM` on single-threaded WebGL (`variant/thread_support=false`)!** Forcing `PLAYBACK_TYPE_STREAM` decodes Ogg Vorbis and runs the software mixer synchronously on the browser's single main render thread, causing severe buffer-underrun crackling / distorted "broken singing" audio whenever 3D frames fluctuate.
- Always configure `[audio]` in `game/project.godot` with `general/default_playback_type.web=1` (`PLAYBACK_TYPE_SAMPLE`) and `driver/output_latency.web=60`, and set `player.playback_type = AudioServer.PLAYBACK_TYPE_SAMPLE if OS.has_feature("web") else AudioServer.PLAYBACK_TYPE_DEFAULT` so browser-native Web Audio plays off the main render thread with zero crackle!
- **Mix Balance**: Keep `BGM` bus clearly audible (`-2.0` to `-4.0 dB` trim) and `SFX` bus supportive (`-8.0` to `-10.0 dB` trim). Attenuate and space out repetitive locomotion SFX (water strokes, footsteps) so they enrich the music instead of drowning it out.
- **Import Loop Modes**: Ensure all `sfx_*.wav.import` files use `edit/loop_mode=1` (`LOOP_DISABLED`) and all `bgm_*.ogg.import` files use `loop=true`.

### 5. Mandatory Verification Gate
```bash
smitharness-tool audio-verify --repo .
```
Confirm every `.wav` and `.ogg` returns `"passed": true`, `"game_synced": true`, non-clipping Peak <= `-0.3 dBFS`, healthy dynamic range, and spectrogram PNG rendered in `audio/previews/<name>.png`. Inspect the spectrograms to confirm rich harmonic/broadband texture (not a single flat tone).
