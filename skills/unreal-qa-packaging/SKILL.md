---
name: unreal-qa-packaging
version: 1
description: Unreal Engine 5.9 headless Automation tests, RunUAT BuildCookRun multi-platform packaging, offscreen QA video/screenshot capture, and object storage deliverables.
---

# Unreal Engine 5.9 QA & Multi-Platform Packaging Skill

## When to Use
Use whenever configuring QA camera bookmarks/sequences, Automation test coverage, Cook/Stage settings, or diagnosing `RunUAT BuildCookRun` packaging errors across Win64 / macOS / Linux / Android / iOS.

## Non-Negotiable Rules
1. **Zero Broken References & Zero Warnings Gate**: Every package in `/Game/` must pass `game/Content/Python/smitharness_validate.py` (`SMITHARNESS_UE_VALIDATE_JSON` with `"passed": true`) before Cook/Package.
2. **Deterministic Automation Tests**: Keep `Project.*` C++ Automation tests fast, deterministic, and runnable under `-NullRHI -unattended -nop4`, emitting `SMITHARNESS_TESTS_JSON`.
3. **Offscreen QA Visual Evidence**: Maintain `game/Content/Python/smitharness_capture_qa.py` to capture ≥ 4 crisp gameplay/environment angles (1280x720+) and a smooth MP4 walkthrough (`qa_playtest.mp4`) for the Multimodal Aesthetic Critic and Producer review.
4. **Multi-Platform Hygiene**: Verify every target platform listed in `project.target_platforms` has required maps included in `DefaultEngine.ini` (`MapsToCook`) and uses platform-appropriate texture/shader compression budgets.
