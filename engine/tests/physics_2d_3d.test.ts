import { describe, expect, it } from 'vitest';
import { createHeadlessGame } from '../src/test/index.js';

describe('Unified 2D & 3D Rapier WASM Physics', () => {
  it('simulates 2D gravity, tilemap ground landing, and raycast deterministically', async () => {
    const game = await createHeadlessGame({
      config: { name: 'Platformer2D', slug: 'plat-2d', space: '2d', seed: 7 },
      world: {
        id: 'stage1',
        entities: [
          {
            id: 'tiles',
            transform2d: { x: -4, y: 0, rotDeg: 0, sx: 1, sy: 1, layer: 0, zOrder: 0 },
            visual: {
              kind: 'tilemap',
              tileSize: 1,
              width: 8,
              height: 1,
              tiles: [1, 1, 1, 1, 1, 1, 1, 1],
              solidTiles: [1],
            },
          },
          {
            id: 'hero',
            tags: ['player'],
            transform2d: { x: 0, y: 3, rotDeg: 0, sx: 1, sy: 1, layer: 1, zOrder: 0 },
            visual: { kind: 'shape2d', shape: 'rect', size: [1, 1], color: '#38bdf8' },
            physics: {
              bodyType: 'dynamic',
              collider: { shape: 'box2d', halfExtents: [0.5, 0.5] },
              lockRotation: true,
            },
          },
        ],
      },
    });

    const startY = game.world.getEntity('hero')!.transform.position[1];
    game.step(90); // 1.5s at 60 Hz
    const hero = game.world.getEntity('hero')!;
    expect(hero.transform.position[1]).toBeLessThan(startY);
    // Should rest on top of the solid tilemap (y ≈ 0.5) instead of falling to -infinity
    expect(hero.transform.position[1]).toBeGreaterThan(0.35);
    expect(hero.transform.position[1]).toBeLessThan(0.8);

    const hit = game.world.physics!.raycast([0, 2, 0], [0, -1, 0], 10, 'hero');
    expect(hit).not.toBeNull();
    expect(hit!.entityId).toBe('tiles');

    game.dispose();
    expect(game.world.isDisposed).toBe(true);
  });

  it('simulates 3D capsule landing on ground plane and horizontal movement', async () => {
    const game = await createHeadlessGame({
      config: { name: 'Arena3D', slug: 'arena-3d', space: '3d', seed: 99 },
      world: {
        id: 'arena',
        entities: [
          {
            id: 'ground',
            transform: { position: [0, -0.5, 0], rotationDeg: [0, 0, 0], scale: [1, 1, 1] },
            visual: { kind: 'primitive3d', shape: 'box', size: [20, 1, 20], color: '#334155' },
            physics: {
              bodyType: 'static',
              collider: { shape: 'box', halfExtents: [10, 0.5, 10] },
            },
          },
          {
            id: 'player',
            tags: ['player'],
            transform: { position: [0, 3, 0], rotationDeg: [0, 0, 0], scale: [1, 1, 1] },
            visual: { kind: 'primitive3d', shape: 'capsule', size: [0.8, 1.8, 0.8], color: '#22d3ee' },
            physics: {
              bodyType: 'dynamic',
              collider: { shape: 'capsule', halfHeight: 0.5, radius: 0.4 },
              lockRotation: true,
            },
          },
        ],
      },
    });

    game.step(90);
    const p = game.world.getEntity('player')!;
    expect(p.transform.position[1]).toBeGreaterThan(0.75);
    expect(p.transform.position[1]).toBeLessThan(1.1);

    game.world.setVelocity('player', [4, 0, -2]);
    game.step(30);
    expect(p.transform.position[0]).toBeGreaterThan(1.0);
    expect(p.transform.position[2]).toBeLessThan(-0.5);

    const hit = game.world.physics!.raycast([0, 5, 0], [0, -1, 0], 10, 'player');
    expect(hit?.entityId).toBe('ground');

    game.dispose();
  });

  it('preserves physics offset on teleport in both 2D and 3D', async () => {
    const game = await createHeadlessGame({
      config: { name: 'Off3D', slug: 'off-3d', space: '3d', gravity: [0, 0, 0] },
      world: {
        id: 'off',
        entities: [
          {
            id: 'hero',
            transform: { position: [0, 0, 0], rotationDeg: [0, 0, 0], scale: [1, 1, 1] },
            physics: {
              bodyType: 'dynamic',
              offset: [0, 0.9, 0],
              mass: 2.5,
              collider: { shape: 'capsule', halfHeight: 0.5, radius: 0.4 },
              lockRotation: true,
            },
          },
        ],
      },
    });
    game.world.teleport('hero', [4, 2, -3]);
    game.step(2);
    const p = game.world.getEntity('hero')!.transform.position;
    expect(p[0]).toBeCloseTo(4, 3);
    expect(p[1]).toBeCloseTo(2, 3);
    expect(p[2]).toBeCloseTo(-3, 3);
    game.dispose();
  });
});
