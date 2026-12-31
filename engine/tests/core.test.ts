import { describe, expect, it } from 'vitest';
import {
  EngineConfigSchema,
  World,
  WorldSchema,
  normalizeTransform,
  type GameSystem,
} from '../src/index.js';

describe('Smitharness Engine Core', () => {
  it('normalizes transform2d onto canonical XY plane with deterministic layer ordering', () => {
    const t = normalizeTransform(undefined, {
      x: 3,
      y: 4,
      rotDeg: 45,
      sx: 2,
      sy: 1.5,
      layer: 2,
      zOrder: 5,
    });
    expect(t.position[0]).toBe(3);
    expect(t.position[1]).toBe(4);
    expect(t.position[2]).toBeCloseTo(0.205, 6);
    expect(t.rotationDeg).toEqual([0, 0, 45]);
    expect(t.scale).toEqual([2, 1.5, 1]);
  });

  it('produces bit-identical replay across two independent runs with the same seed', () => {
    const cfg = EngineConfigSchema.parse({ name: 'Det', slug: 'det', space: '2.5d', seed: 1337 });
    const worldSpec = WorldSchema.parse({
      id: 'main',
      entities: [
        {
          id: 'runner',
          transform: { position: [0, 0, 0], rotationDeg: [0, 0, 0], scale: [1, 1, 1] },
          tags: ['player'],
          state: { score: 0 },
        },
      ],
    });

    const makeSystem = (): GameSystem => ({
      name: 'walker',
      update(w) {
        const p = w.getEntity('runner');
        if (!p) return;
        const jitter = w.rng.range(-0.5, 0.5);
        w.setVelocity('runner', [2.0 + jitter, 0, 0]);
        p.state['score'] = Number(p.state['score'] ?? 0) + w.rng.int(1, 5);
      },
    });

    const runOnce = () => {
      const w = new World({ config: cfg, worldSpec, systems: [makeSystem()] });
      for (let i = 0; i < 120; i++) w.stepFixed();
      const runner = w.getEntity('runner')!;
      const out = { pos: [...runner.transform.position], score: runner.state['score'], tick: w.tick };
      w.dispose();
      return out;
    };

    const a = runOnce();
    const b = runOnce();
    expect(a).toEqual(b);
    expect(a.tick).toBe(120);
    expect(a.pos[0]).toBeGreaterThan(2);
  });

  it('rejects non-finite transforms immediately', () => {
    const cfg = EngineConfigSchema.parse({ name: 'NanCheck', slug: 'nan', space: '3d' });
    const worldSpec = WorldSchema.parse({
      id: 'main',
      entities: [{ id: 'ball', transform: { position: [0, 0, 0], rotationDeg: [0, 0, 0], scale: [1, 1, 1] } }],
    });
    const w = new World({ config: cfg, worldSpec });
    w.setVelocity('ball', [Number.NaN, 0, 0]);
    expect(() => w.stepFixed()).toThrow(/Non-finite transform/);
    w.dispose();
  });

  it('caps EventBus queue size and accumulates elapsedSec across variable stepFixed dt', () => {
    const cfg = EngineConfigSchema.parse({ name: 'BusCheck', slug: 'bus', space: '2d' });
    const worldSpec = WorldSchema.parse({ id: 'main', entities: [] });
    const w = new World({ config: cfg, worldSpec });
    for (let i = 0; i < 700; i++) {
      w.events.emit('ping', { i }, i);
    }
    expect(w.events.drain().length).toBeLessThanOrEqual(512);
    w.stepFixed(0.05);
    w.stepFixed(0.1);
    expect(w.timeSec).toBeCloseTo(0.15, 6);
    w.dispose();
  });
});
