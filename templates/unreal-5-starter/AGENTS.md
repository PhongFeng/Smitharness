# __GAME_NAME__ — Agent Operating Rules (Unreal Engine 5.9)

- Engine: **Unreal Engine 5.9+** (Multi-platform native build — Win64 / macOS / Linux / Android / iOS, non-Web).
- **C++ Primary + Thin Blueprints**: Author all gameplay systems, state machines, and tests in pure-text C++ under `game/Source/Game/`. Keep Blueprints strictly as thin data/assembly shells.
- **OFPA + Git LFS**: Keep World Partition and One File Per Actor (OFPA) enabled for all maps so actors remain isolated per file. Never disable `.gitattributes` Git LFS tracking for `.uasset`/`.umap`/`.glb`/`.wav`.
- **Official Unreal MCP (`unreal`)**: When Editor MCP is live at `http://127.0.0.1:8000/mcp`, discover tools via `list_toolsets` / `describe_tools` and execute via `call_tool` (`EditorToolset`, `BlueprintToolsets`, `AutomationTestToolset`, `SceneCaptureToolset`, and `SmitharnessToolset` for Interchange GLB import and asset validation).
- **Persistent Hot-Cache Workspace**: Never delete `game/Intermediate/`, `game/Binaries/`, or `DerivedDataCache/`.
- **Verification**: Run `smitharness-tool engine-verify --repo .` before finishing.
- Do NOT run `git push` or switch branches — Smitharness Merge Queue handles merging and pushing.
