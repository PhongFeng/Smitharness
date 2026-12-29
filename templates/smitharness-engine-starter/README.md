# __GAME_NAME__

__GAME_DESCRIPTION__

- **Engine**: Smitharness Engine (`@smitharness/engine` — Unified 2D / 3D / 2.5D AI-Native Engine)
- **Space Mode**: `__GAME_SPACE__`
- **Repository Slug**: `__GAME_SLUG__`

## Directory Structure

- `docs/` — GDD, Art Bible, Audio Bible, RRC, Tech Architecture & Budgets
- `art/` — Blender 5.3 scripts, 2D sprites/atlases, exported `.glb`/`.png` & manifest
- `audio/` — Audio generation scripts, exported `.ogg`/`.wav` & manifest
- `ui/` — UI specification
- `game/` — Pure-text worlds, OFPA prefabs, declarative UI screens, strict TS ECS systems & headless tests
- `.smitharness/` — Project memory, distilled lessons, eval scorecards & semantic QA script

## Local Verification

```bash
smitharness-tool engine-verify --repo .
smitharness-tool engine-qa --repo .
```
