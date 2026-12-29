import {
  AssetManifestSchema,
  EngineConfigSchema,
  PrefabSchema,
  UIScreenSchema,
  WorldSchema,
  type AssetManifestInput,
  type EngineConfigInput,
  type PrefabSpec,
  type StateAssertion,
  type UIScreenSpec,
} from '../schema/index.js';
import { World, type GameSystem } from '../core/world.js';
import { createPhysicsWorld } from '../physics/factory.js';
import { NullRenderer } from '../render/null_renderer.js';
import { NullAudioManager } from '../audio/audio_manager.js';
import { EngineInspector, type EngineSnapshot } from '../inspector/inspector.js';
import { collectUISnapshotHeadless } from '../ui/ui_renderer.js';

export interface HeadlessGameOptions {
  config: EngineConfigInput | Record<string, unknown>;
  assets?: AssetManifestInput | Record<string, unknown>;
  world: unknown;
  prefabs?: Record<string, unknown>;
  uiScreen?: unknown;
  systems?: GameSystem[];
  enablePhysics?: boolean;
}

export interface HeadlessGame {
  readonly world: World;
  readonly inspector: EngineInspector;
  step(ticks?: number): void;
  snapshot(): EngineSnapshot;
  dispose(): void;
}

export async function createHeadlessGame(opts: HeadlessGameOptions): Promise<HeadlessGame> {
  const config = EngineConfigSchema.parse(opts.config);
  const assets = AssetManifestSchema.parse(opts.assets ?? {});
  const worldSpec = WorldSchema.parse(opts.world);
  const prefabs: Record<string, PrefabSpec> = {};
  for (const [k, raw] of Object.entries(opts.prefabs ?? {})) {
    prefabs[k] = PrefabSchema.parse(raw);
  }
  const uiSpec: UIScreenSpec | null = opts.uiScreen ? UIScreenSchema.parse(opts.uiScreen) : null;

  const effectiveSpace = worldSpec.space ?? config.space;
  const physicsSpace = worldSpec.physicsSpace ?? (effectiveSpace === '2d' ? '2d' : '3d');
  const physics =
    opts.enablePhysics === false ? undefined : await createPhysicsWorld(physicsSpace, config.gravity);

  const world = new World({
    config,
    worldSpec,
    prefabs,
    physics,
    systems: opts.systems,
  });

  const renderer = new NullRenderer();
  await renderer.init(null, world, assets);
  const audio = new NullAudioManager();
  const inspector = new EngineInspector(world, renderer, null, audio);

  return {
    world,
    inspector,
    step(ticks = 1) {
      for (let i = 0; i < ticks; i++) {
        world.stepFixed();
      }
    },
    snapshot() {
      const snap = inspector.snapshot();
      if (uiSpec) {
        snap.ui = collectUISnapshotHeadless(uiSpec, world.gameState);
      }
      return snap;
    },
    dispose() {
      audio.dispose();
      renderer.dispose();
      world.dispose();
    },
  };
}

function readPath(obj: unknown, path: string): unknown {
  const parts = path.split('.');
  let cur: unknown = obj;
  for (const p of parts) {
    if (cur && typeof cur === 'object' && p in (cur as Record<string, unknown>)) {
      cur = (cur as Record<string, unknown>)[p];
    } else {
      return undefined;
    }
  }
  return cur;
}

export function evaluateAssertion(snap: EngineSnapshot, assertion: StateAssertion): { ok: boolean; detail: string } {
  let actual: unknown;
  if (assertion.entityId) {
    const ent = snap.entities.find((e) => e.id === assertion.entityId);
    if (!ent) {
      return { ok: false, detail: `Entity "${assertion.entityId}" not found` };
    }
    actual = readPath(ent, assertion.field);
    if (actual === undefined) {
      actual = readPath(ent.state, assertion.field);
    }
  } else {
    actual = readPath(snap.gameState, assertion.field);
    if (actual === undefined) {
      actual = readPath(snap, assertion.field);
    }
  }

  const expected = assertion.value;
  let ok = false;
  switch (assertion.op) {
    case 'exists':
      ok = actual !== undefined && actual !== null;
      break;
    case 'eq':
      ok = actual === expected;
      break;
    case 'ne':
      ok = actual !== expected;
      break;
    case 'gt':
      ok = typeof actual === 'number' && typeof expected === 'number' && actual > expected;
      break;
    case 'gte':
      ok = typeof actual === 'number' && typeof expected === 'number' && actual >= expected;
      break;
    case 'lt':
      ok = typeof actual === 'number' && typeof expected === 'number' && actual < expected;
      break;
    case 'lte':
      ok = typeof actual === 'number' && typeof expected === 'number' && actual <= expected;
      break;
    case 'contains':
      ok =
        (typeof actual === 'string' && typeof expected === 'string' && actual.includes(expected)) ||
        (Array.isArray(actual) && actual.includes(expected));
      break;
  }
  return {
    ok,
    detail: `${assertion.entityId ?? 'world'}.${assertion.field} (${JSON.stringify(actual)}) ${assertion.op} ${JSON.stringify(expected)}`,
  };
}

export interface TestCaseResult {
  name: string;
  passed: boolean;
  error?: string;
}

export async function runSmitharnessTestSuite(
  cases: Array<{ name: string; fn: () => Promise<void> | void }>,
): Promise<{ passed: boolean; total: number; failed: number; cases: TestCaseResult[] }> {
  const results: TestCaseResult[] = [];
  for (const tc of cases) {
    try {
      await tc.fn();
      results.push({ name: tc.name, passed: true });
    } catch (err) {
      results.push({
        name: tc.name,
        passed: false,
        error: err instanceof Error ? err.message : String(err),
      });
    }
  }
  const failed = results.filter((r) => !r.passed).length;
  const summary = {
    passed: failed === 0,
    total: results.length,
    failed,
    cases: results,
  };
  console.log(`SMITHARNESS_TESTS_JSON:${JSON.stringify(summary)}`);
  return summary;
}
