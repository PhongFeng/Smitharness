---
name: procedural-audio
version: 1
description: Deterministic Python DSP synthesis of 3D game SFX and looping ambient/BGM exported as 44.1 kHz 16-bit WAV for Godot 4 Web.
---

# Procedural Audio Synthesis Skill

## When to Use
Use whenever creating or refining sound effects (SFX: pickup, jump, footsteps, UI click, victory fanfare) or looping ambient/music tracks.

## Pipeline Steps
1. **Deterministic Python Generator**: Write `audio/scripts/generate_audio.py` (or per-clip scripts) using `numpy`, `scipy`, and standard `wave` (fixed `np.random.default_rng(seed)` so output is reproducible).
2. **Musical & Physical Sound Design**:
   - Layer oscillators (sine/triangle/filtered noise), pitch envelopes, resonant filters (`scipy.signal.butter`), short attack/release envelopes to eliminate clicks/pops, and subtle harmonic richness.
   - For looping ambient/BGM, crossfade start/end samples cleanly for click-free loops.
3. **Mastering & Loudness Discipline**:
   - Sample rate: `44100 Hz`, 16-bit signed PCM `.wav`.
   - Normalize peak to `-2.0 dBFS` (strict ceiling `< -0.5 dBFS`, zero clipping).
   - Ensure RMS is between `-28 dBFS` and `-10 dBFS` (clearly audible, never silent).
4. **Export & Manifest**:
   - Save to `audio/exports/<clip>.wav` AND copy to `game/assets/audio/<clip>.wav`.
   - Update `audio/manifest.yaml` with clip ID, purpose, script path, duration, and status.
5. **Mandatory Verification Gate**:
   ```bash
   smitharness-tool audio-verify --repo .
   ```
   Confirm every clip returns `"passed": true`.
