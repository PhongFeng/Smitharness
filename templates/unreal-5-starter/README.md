# __GAME_NAME__

__GAME_DESCRIPTION__

- **Engine**: Unreal Engine 5.9+ (Multi-platform native build; OFPA + Official Unreal MCP + C++ Primary)
- **Repository Slug**: `__GAME_SLUG__`

## Directory Structure
- `docs/` — GDD, Art Bible, Audio Bible, RRC & Technical Architecture
- `art/` — Blender 5.3 scripts, `.glb` PBR exports & manifest (Git LFS)
- `audio/` — Audio generation scripts, `.wav`/`.ogg` exports & manifest (Git LFS)
- `game/` — `Game.uproject`, C++ `Source/`, OFPA `Content/`, `Content/Python/` MCP & QA automation scripts
- `.smitharness/` — Project memory, distilled lessons & eval scorecards

## Local Verification
```bash
smitharness-tool engine-verify --repo .
```
