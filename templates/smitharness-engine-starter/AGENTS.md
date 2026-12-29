# __GAME_NAME__ — Agent Operating Rules

- Engine: **Smitharness Engine** (`@smitharness/engine`, space mode `__GAME_SPACE__`).
- Never import raw `three` or `@dimforge/rapier*` inside `game/src/`; use only `@smitharness/engine` APIs.
- Keep worlds (`game/worlds/*.world.json`), prefabs (`game/prefabs/*.prefab.json`), UI screens (`game/ui/*.ui.json`), and assets (`game/assets.manifest.json`) split as clean OFPA JSON files.
- 3D/2D Art: Mirror exported models to `game/assets/models/` (or sprites to `game/assets/sprites/`) and register every asset in `game/assets.manifest.json` and `art/manifest.yaml`.
- Audio: Mirror exported `.ogg`/`.wav` to `game/assets/audio/` and register in `game/assets.manifest.json` and `audio/manifest.yaml`.
- UI: Keep all interactive controls declared in `game/ui/*.ui.json` with unique `id` (`data-ui-id`) so semantic QA (`click_ui`) works deterministically.
- Verification: Before finishing, run `smitharness-tool engine-verify --repo .` (zero schema/TS/test issues).
- Do NOT run `git push` or switch branches — Smitharness Merge Queue handles merging and pushing.
