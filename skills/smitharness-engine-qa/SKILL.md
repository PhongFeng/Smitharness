---
name: smitharness-engine-qa
version: 1
description: Smitharness Engine headless deterministic simulation tests and white-box Semantic Inspector Chrome QA scripts.
---

# Smitharness Engine QA & Verification Skill

## When to Use
Use whenever adding gameplay verification tests (`game/tests/*.test.ts`) or updating `.smitharness/qa_script.json` for automated browser and multimodal Critic evaluation.

## Non-Negotiable Rules
1. **Fast Headless Deterministic Tests First**: Cover every core mechanic (movement, collision, scoring, win/lose states, save/reset) inside `game/tests/*.test.ts` using `createHeadlessGame`, `evaluateAssertion`, and `runSmitharnessTestSuite` (which prints `SMITHARNESS_TESTS_JSON:...`).
2. **White-Box Semantic Chrome QA**: Maintain `.smitharness/qa_script.json` using semantic actions whenever possible:
   - Use `click_ui` with `ui_id` instead of fragile relative pixel clicks.
   - Use `assert_state` to verify real gameplay state (`phase`, `score`, `entity.pos`, `entity.state.hp`) via `window.__SMITHARNESS_ENGINE__.snapshot()`.
   - Include at least one `debug_screenshot` (`mode: "colliders"`) alongside normal gameplay screenshots so the Multimodal Aesthetic Critic can verify both art quality and collider-to-mesh alignment.
3. **Zero Leaks & Clean Budget**: Always call `game.dispose()` at the end of every headless test and keep Web bundle size within `engine.config.json` `budgets.maxBundleMb`.
4. **Verification Gate**: Run `smitharness-tool engine-verify --repo .` and `smitharness-tool engine-qa --repo .`.
