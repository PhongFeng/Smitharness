import {
  AssetManifestSchema,
  EngineConfigSchema,
  PrefabSchema,
  UIScreenSchema,
  WorldSchema,
  type AssetManifest,
  type AssetManifestInput,
  type EngineConfig,
  type EngineConfigInput,
  type PrefabSpec,
  type UIScreenSpec,
  type WorldSpec,
} from '../schema/index.js';
import { World, type GameSystem } from '../core/world.js';
import { createPhysicsWorld } from '../physics/factory.js';
import { ThreeRenderer } from '../render/three_renderer.js';
import type { SceneRenderer } from '../render/types.js';
import { DeclarativeUIRenderer } from '../ui/ui_renderer.js';
import { WebAudioManager, type AudioBackend } from '../audio/audio_manager.js';
import { EngineInspector } from '../inspector/inspector.js';

export interface MountGameOptions {
  container: HTMLElement;
  config: EngineConfigInput | Record<string, unknown>;
  assets?: AssetManifestInput | Record<string, unknown>;
  world: unknown;
  prefabs?: Record<string, unknown>;
  uiScreen?: unknown;
  systems?: GameSystem[];
  renderer?: SceneRenderer;
  audio?: AudioBackend;
}

export interface GameApp {
  readonly config: EngineConfig;
  readonly assets: AssetManifest;
  readonly world: World;
  readonly renderer: SceneRenderer;
  readonly ui: DeclarativeUIRenderer;
  readonly audio: AudioBackend;
  readonly inspector: EngineInspector;
  start(): void;
  stop(): void;
  dispose(): void;
}

export async function mountGame(opts: MountGameOptions): Promise<GameApp> {
  const config = EngineConfigSchema.parse(opts.config);
  const assets = AssetManifestSchema.parse(opts.assets ?? {});
  const worldSpec: WorldSpec = WorldSchema.parse(opts.world);
  const prefabs: Record<string, PrefabSpec> = {};
  for (const [k, raw] of Object.entries(opts.prefabs ?? {})) {
    prefabs[k] = PrefabSchema.parse(raw);
  }
  const uiSpec: UIScreenSpec | null = opts.uiScreen ? UIScreenSchema.parse(opts.uiScreen) : null;

  const effectiveSpace = worldSpec.space ?? config.space;
  const physicsSpace = worldSpec.physicsSpace ?? (effectiveSpace === '2d' ? '2d' : '3d');
  const physics = await createPhysicsWorld(physicsSpace, config.gravity);

  const world = new World({
    config,
    worldSpec,
    prefabs,
    physics,
    systems: opts.systems,
  });

  const renderer = opts.renderer ?? new ThreeRenderer();
  await renderer.init(opts.container, world, assets);

  const ui = new DeclarativeUIRenderer();
  if (uiSpec) {
    ui.mount(opts.container, uiSpec, world);
  }

  const audio = opts.audio ?? new WebAudioManager(assets);
  const inspector = new EngineInspector(world, renderer, ui, audio);
  inspector.attachToWindow();

  const onKeyDown = (e: KeyboardEvent) => {
    world.input.pressKey(e.code);
  };
  const onKeyUp = (e: KeyboardEvent) => {
    world.input.releaseKey(e.code);
  };
  const onBlur = () => {
    world.input.reset();
  };
  const onVisibility = () => {
    if (document.hidden) world.input.reset();
  };
  window.addEventListener('keydown', onKeyDown);
  window.addEventListener('keyup', onKeyUp);
  window.addEventListener('blur', onBlur);
  document.addEventListener('visibilitychange', onVisibility);

  let rafId = 0;
  let running = false;
  let lastTs = 0;

  const frame = (ts: number) => {
    if (!running) return;
    const dtSec = lastTs > 0 ? (ts - lastTs) / 1000 : config.fixedDt;
    lastTs = ts;
    world.advanceFrame(dtSec);
    renderer.syncWorld(world, dtSec);
    ui.sync(world);
    renderer.render(world);
    rafId = window.requestAnimationFrame(frame);
  };

  const start = () => {
    if (running) return;
    running = true;
    lastTs = 0;
    renderer.syncWorld(world, 0);
    ui.sync(world);
    renderer.render(world);
    rafId = window.requestAnimationFrame(frame);
  };

  const stop = () => {
    running = false;
    if (rafId) {
      window.cancelAnimationFrame(rafId);
      rafId = 0;
    }
  };

  const dispose = () => {
    stop();
    window.removeEventListener('keydown', onKeyDown);
    window.removeEventListener('keyup', onKeyUp);
    window.removeEventListener('blur', onBlur);
    document.removeEventListener('visibilitychange', onVisibility);
    inspector.detachFromWindow();
    ui.unmount();
    audio.dispose();
    renderer.dispose();
    world.dispose();
  };

  return {
    config,
    assets,
    world,
    renderer,
    ui,
    audio,
    inspector,
    start,
    stop,
    dispose,
  };
}
