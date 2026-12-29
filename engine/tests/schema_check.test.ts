import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { checkSmitharnessProject } from '../src/cli/check.js';

function writeSyntheticGlb(filePath: string, animations: string[], heightM: number): void {
  const gltf = {
    asset: { version: '2.0' },
    accessors: [
      { componentType: 5126, count: 3, type: 'VEC3', min: [-0.5, 0, -0.5], max: [0.5, heightM, 0.5] },
    ],
    meshes: [{ name: 'Mesh', primitives: [{ attributes: { POSITION: 0 }, mode: 4 }] }],
    animations: animations.map((name) => ({ name })),
  };
  let jBuf = Buffer.from(JSON.stringify(gltf), 'utf-8');
  const pad = (4 - (jBuf.length % 4)) % 4;
  if (pad > 0) jBuf = Buffer.concat([jBuf, Buffer.alloc(pad, 0x20)]);
  const header = Buffer.alloc(20);
  header.write('glTF', 0, 'ascii');
  header.writeUInt32LE(2, 4);
  header.writeUInt32LE(20 + jBuf.length, 8);
  header.writeUInt32LE(jBuf.length, 12);
  header.writeUInt32LE(0x4e4f534a, 16);
  fs.mkdirSync(path.dirname(filePath), { recursive: true });
  fs.writeFileSync(filePath, Buffer.concat([header, jBuf]));
}

describe('Static Schema & Asset Linker (smitharness-engine check)', () => {
  it('passes a valid project and catches missing clips, bounds mismatches, and unknown UI IDs', () => {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'sh-engine-chk-'));
    try {
      const write = (rel: string, data: unknown) => {
        const fp = path.join(tmp, rel);
        fs.mkdirSync(path.dirname(fp), { recursive: true });
        fs.writeFileSync(fp, JSON.stringify(data, null, 2), 'utf-8');
      };

      writeSyntheticGlb(path.join(tmp, 'game/assets/models/hero.glb'), ['Idle', 'Run'], 1.8);
      write('game/engine.config.json', { name: 'Demo', slug: 'demo', space: '3d' });
      write('game/assets.manifest.json', {
        models: { hero: { path: 'assets/models/hero.glb', animations: ['Idle', 'Run'] } },
      });
      write('game/prefabs/hero.prefab.json', {
        id: 'hero',
        visual: { kind: 'mesh', modelId: 'hero', clip: 'Run' },
        physics: { bodyType: 'dynamic', collider: { shape: 'capsule', halfHeight: 0.5, radius: 0.4 } },
      });
      write('game/worlds/main.world.json', {
        id: 'main',
        entities: [{ id: 'player', prefab: 'hero' }],
      });
      write('game/ui/hud.ui.json', {
        id: 'hud',
        root: {
          id: 'hud_root',
          kind: 'panel',
          children: [{ id: 'btn_start', kind: 'button', text: 'Start', action: 'game:start' }],
        },
      });
      write('.smitharness/qa_script.json', {
        steps: [{ action: 'click_ui', ui_id: 'btn_start' }],
      });

      const ok = checkSmitharnessProject(tmp, { skipTypecheck: true });
      expect(ok.passed).toBe(true);
      expect(ok.issues).toEqual([]);

      // Introduce 3 semantic bugs: unknown animation clip, giant bounds mismatch, unknown qa ui_id
      write('game/prefabs/hero.prefab.json', {
        id: 'hero',
        visual: { kind: 'mesh', modelId: 'hero', clip: 'FlyBackflip' },
        physics: { bodyType: 'dynamic', collider: { shape: 'box', halfExtents: [0.1, 0.1, 0.1] } },
      });
      write('.smitharness/qa_script.json', {
        steps: [{ action: 'click_ui', ui_id: 'btn_nonexistent' }],
      });

      const bad = checkSmitharnessProject(tmp, { skipTypecheck: true });
      expect(bad.passed).toBe(false);
      const codes = bad.issues.map((i) => i.code);
      expect(codes).toContain('UNKNOWN_ANIM_CLIP');
      expect(codes).toContain('BOUNDS_MISMATCH');
      expect(codes).toContain('UNKNOWN_UI_ID');
    } finally {
      fs.rmSync(tmp, { recursive: true, force: true });
    }
  });
});
