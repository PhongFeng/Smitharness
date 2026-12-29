---
name: smitharness-engine-ui
version: 1
description: Smitharness Engine declarative JSON UI screens (game/ui/*.ui.json), theme tokens, state bindings, and semantic data-ui-id contracts.
---

# Smitharness Engine Declarative UI Skill

## When to Use
Use whenever designing or updating menus, HUDs, pause screens, health/resource bars, or theme styling in `game/ui/*.ui.json`.

## Non-Negotiable Rules
1. **Declarative JSON Only**: Author all HUD and menu layouts in `game/ui/*.ui.json` using the supported nodes (`panel`, `row`, `column`, `label`, `button`, `bar`, `spacer`). Never build ad-hoc raw DOM manipulation inside gameplay systems.
2. **Stable Unique Semantic IDs**: Every interactive element and observable indicator MUST have a unique semantic `id` (e.g., `btn_start`, `btn_retry`, `lbl_score`, `bar_hp`). The engine automatically binds `data-ui-id` so Playwright QA (`click_ui`) clicks deterministically without brittle coordinate guessing.
3. **One-Way Data Flow**: Bind display values via `bind` (e.g., `"score"`, `"phase"`) and visibility via `visibleWhen` (`"phase == title"`). Buttons emit actions via `action` (e.g., `"game:start"`) handled on `world.events.on('ui:action', ...)`.
4. **Readability & Contrast**: Ensure crisp contrast against 2D/3D backgrounds across 1280x720 and 1920x1080 viewports, with CJK-friendly font stacks and zero overlapping panels.
5. **Verification Gate**: Run `smitharness-tool engine-verify --repo .` to validate schema integrity, unique UI IDs, and `.smitharness/qa_script.json` `click_ui` references.
