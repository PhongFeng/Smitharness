---
name: unreal-cpp-architecture
version: 1
description: Unreal Engine 5.9 C++-primary architecture, thin Blueprint shells, World Partition OFPA, Git LFS discipline, and Automation tests.
---

# Unreal Engine 5.9 C++ Architecture Skill

## When to Use
Use whenever designing or implementing gameplay systems, character controllers, UI widgets, rendering/lighting configurations, or Automation tests in an Unreal Engine 5.9 repository (`game/Game.uproject`).

## Non-Negotiable Rules
1. **C++ Primary + Thin Blueprints**: Author all core gameplay rules, state machines, and math in pure-text C++ under `game/Source/Game/`. Keep Blueprints strictly as thin data/asset wiring shells so Git diffs stay readable and mergeable.
2. **OFPA & World Partition**: Always keep `bEnableExternalActorsByDefault=True` (One File Per Actor) on maps so level actors live in isolated external actor files rather than monolithic `.umap` blobs.
3. **Git LFS & Persistent Caches**: Keep `.gitattributes` tracking `*.uasset`, `*.umap`, `*.glb`, `*.fbx`, `*.wav`, `*.ogg`. NEVER delete `game/Intermediate/`, `game/Binaries/`, or shared DDC directories.
4. **Cross-Platform Scalability**: Avoid Win64-only APIs in core gameplay code; support Lumen / Lumen Lite scalability profiles cleanly across Win64, macOS, Linux, and mobile targets.
5. **Automated Tests & Verification Gate**: Extend C++ Automation Tests under `game/Source/Game/Tests/` printing `SMITHARNESS_TESTS_JSON:...`, and run before finishing:
   ```bash
   smitharness-tool engine-verify --repo .
   ```
