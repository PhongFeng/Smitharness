import { describe, expect, it } from 'vitest';
import { createHeadlessGame, evaluateAssertion } from '../src/test/index.js';
import { introspectEngineManifest } from '../src/cli/introspect.js';

describe('Semantic Inspector & Declarative UI Assertions', () => {
  it('captures semantic snapshots, injects state, toggles debug mode, and evaluates assertions', async () => {
    const game = await createHeadlessGame({
      config: { name: 'InspectDemo', slug: 'inspect-demo', space: '2.5d' },
      world: {
        id: 'main',
        entities: [
          {
            id: 'hero',
            tags: ['player'],
            transform: { position: [1, 2, 0], rotationDeg: [0, 0, 0], scale: [1, 1, 1] },
            state: { hp: 100 },
          },
        ],
      },
      uiScreen: {
        id: 'hud',
        root: {
          id: 'hud_root',
          kind: 'panel',
          children: [
            { id: 'lbl_score', kind: 'label', text: 'Score: {value}', bind: 'score' },
            { id: 'btn_start', kind: 'button', text: 'Play', action: 'game:start', visibleWhen: 'phase == title' },
          ],
        },
      },
      enablePhysics: false,
    });

    game.inspector.injectState({
      phase: 'title',
      score: 25,
      __entities: { hero: { state: { hp: 80 } } },
    });
    game.inspector.setDebugMode('colliders');
    game.inspector.stepFrames(10);

    const snap = game.snapshot();
    expect(snap.engine).toBe('smitharness');
    expect(snap.tick).toBe(10);
    expect(snap.debugMode).toBe('colliders');
    expect(snap.ui.find((u) => u.id === 'lbl_score')?.text).toBe('Score: 25');
    expect(snap.ui.find((u) => u.id === 'btn_start')?.visible).toBe(true);

    expect(evaluateAssertion(snap, { field: 'score', op: 'gte', value: 25 }).ok).toBe(true);
    expect(evaluateAssertion(snap, { entityId: 'hero', field: 'hp', op: 'eq', value: 80 }).ok).toBe(true);
    expect(evaluateAssertion(snap, { entityId: 'hero', field: 'hp', op: 'gt', value: 90 }).ok).toBe(false);

    const manifest = introspectEngineManifest();
    expect(manifest['engine']).toBe('smitharness');
    expect(manifest['spaces']).toEqual(['2d', '3d', '2.5d']);

    game.dispose();
  });
});
