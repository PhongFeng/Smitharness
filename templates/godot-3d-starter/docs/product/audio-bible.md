# Audio Bible — __GAME_NAME__

## AI Multimodal & DSP Audio Standards
- **Music / Looping BGM (`.ogg`)**: Generate locally with `smitharness-media audio-music` (`ACE-Step 1.5`), exported as seamless looping Ogg Vorbis into `audio/exports/bgm_*.ogg` and mirrored to `game/assets/audio/bgm_*.ogg`.
- **Foley / One-Shot SFX (`.wav`)**: Generate locally with `smitharness-media audio-sfx` (`TangoFlux 515M`) or reproducible seeded Python DSP scripts under `audio/scripts/`, exported as `44100 Hz` 16-bit PCM `.wav` (`audio/exports/sfx_*.wav` -> `game/assets/audio/sfx_*.wav`).
- True peak ceiling: `<= -1.0 dBFS` (zero clipping) and mandatory spectrogram verification via `smitharness-tool audio-verify --repo .`.
- Loudness target: SFX RMS between `-22 dBFS` and `-10 dBFS`; Ambient/BGM RMS around `-24 dBFS`.
