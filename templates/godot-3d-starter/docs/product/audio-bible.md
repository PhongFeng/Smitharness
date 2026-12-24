# Audio Bible — __GAME_NAME__

## Procedural DSP Standards
- Sample rate: `44100 Hz`, 16-bit PCM `.wav` (natively imported by Godot 4 Web exports).
- True peak ceiling: `<= -1.0 dBFS` (zero clipping).
- Loudness target: SFX RMS between `-22 dBFS` and `-10 dBFS`; Ambient/BGM RMS around `-24 dBFS`.
- Every script in `audio/scripts/` must be deterministic (seeded RNG) and reproducible via `python3`.
