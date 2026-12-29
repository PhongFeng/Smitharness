import { describe, expect, it } from 'vitest';
import { createHeadlessGame, evaluateAssertion, runSmitharnessTestSuite } from '@smitharness/engine/test';
import config from '../engine.config.json';
import assets from '../assets.manifest.json';
import mainWorld from '../worlds/main.world.json';
import playerPrefab from '../prefabs/player.prefab.json';
import hudScreen from '../ui/hud.ui.json';
import { createPlayerControllerSystem } from '../src/systems/player_controller.js';

describe('Starter Headless Deterministic Tests', () => {
  it('starts from UI action, simulates physics landing, moves player, and updates score', async () => {
    const summary = await runSmitharnessTestSuite([
      {
        name: 'boot_and_start_via_ui_action',
        async fn() {
          const game = await createHeadlessGame({
            config,
            assets,
            world: mainWorld,
            prefabs: { player: playerPrefab },
            uiScreen: hudScreen,
            systems: [createPlayerControllerSystem()],
          });
          game.step(10);
          expect(evaluateAssertion(game.snapshot(), { field: 'phase', op: 'eq', value: 'title' }).ok).toBe(true);

          game.world.input.triggerAction('game:start');
          game.step(30);
          expect(evaluateAssertion(game.snapshot(), { field: 'phase', op: 'eq', value: 'playing' }).ok).toBe(true);

          const x0 = game.world.getEntity('player')!.transform.position[0];
          game.world.input.pressKey('KeyD');
          game.step(30);
          game.world.input.releaseKey('KeyD');

          const snap = game.snapshot();
          expect(evaluateAssertion(snap, { entityId: 'player', field: 'pos.0', op: 'gt', value: x0 + 0.5 }).ok).toBe(true);
          expect(evaluateAssertion(snap, { field: 'score', op: 'gt', value: 0 }).ok).toBe(true);
          game.dispose();
        },
      },
    ]);
    expect(summary.passed).toBe(true);
  });
});
