import type { World } from '../core/world.js';
import type { AudioBackend } from '../audio/audio_manager.js';
import type { DebugOverlayMode, SceneRenderer } from '../render/types.js';
import type { DeclarativeUIRenderer, UIRectSnapshot } from '../ui/ui_renderer.js';
import type { SpaceMode, Vec3 } from '../schema/index.js';

export interface EntitySnapshot {
  id: string;
  prefab?: string;
  tags: string[];
  pos: Vec3;
  vel: Vec3;
  visible: boolean;
  screenBBox?: [number, number, number, number];
  state: Record<string, unknown>;
}

export interface EngineSnapshot {
  engine: 'smitharness';
  tick: number;
  timeSec: number;
  space: SpaceMode;
  physicsSpace: '2d' | '3d';
  worldId: string;
  fps: number;
  drawCalls: number;
  triangles: number;
  debugMode: DebugOverlayMode;
  activeAudio: string[];
  gameState: Record<string, unknown>;
  entities: EntitySnapshot[];
  ui: UIRectSnapshot[];
}

export interface EngineInspectorAPI {
  snapshot(): EngineSnapshot;
  setDebugMode(mode: DebugOverlayMode): void;
  stepFrames(count: number): number;
  injectState(patch: Record<string, unknown>): void;
  clickUi(uiId: string): boolean;
}

export class EngineInspector implements EngineInspectorAPI {
  constructor(
    private readonly world: World,
    private readonly renderer: SceneRenderer,
    private readonly ui: DeclarativeUIRenderer | null,
    private readonly audio: AudioBackend,
  ) {}

  snapshot(): EngineSnapshot {
    const stats = this.renderer.getStats();
    const entities: EntitySnapshot[] = this.world.allEntities().map((e) => ({
      id: e.id,
      prefab: e.prefab,
      tags: Array.from(e.tags),
      pos: [
        Number(e.transform.position[0].toFixed(4)),
        Number(e.transform.position[1].toFixed(4)),
        Number(e.transform.position[2].toFixed(4)),
      ],
      vel: [
        Number(e.velocity[0].toFixed(4)),
        Number(e.velocity[1].toFixed(4)),
        Number(e.velocity[2].toFixed(4)),
      ],
      visible: e.visible,
      screenBBox: this.renderer.projectEntityBBox(e),
      state: structuredClone(e.state),
    }));

    return {
      engine: 'smitharness',
      tick: this.world.tick,
      timeSec: this.world.timeSec,
      space: this.world.space,
      physicsSpace: this.world.physicsSpace,
      worldId: this.world.spec.id,
      fps: stats.fps,
      drawCalls: stats.drawCalls,
      triangles: stats.triangles,
      debugMode: this.renderer.getDebugMode(),
      activeAudio: this.audio.activeChannels(),
      gameState: structuredClone(this.world.gameState),
      entities,
      ui: this.ui ? this.ui.getSnapshot(this.world) : [],
    };
  }

  setDebugMode(mode: DebugOverlayMode): void {
    this.renderer.setDebugMode(mode);
    this.renderer.render(this.world);
  }

  stepFrames(count: number): number {
    const n = Math.max(0, Math.min(6000, Math.floor(count)));
    for (let i = 0; i < n; i++) {
      this.world.stepFixed();
      this.renderer.syncWorld(this.world, this.world.config.fixedDt);
    }
    this.ui?.sync(this.world);
    this.renderer.render(this.world);
    return this.world.tick;
  }

  injectState(patch: Record<string, unknown>): void {
    this.world.injectState(patch);
    this.renderer.syncWorld(this.world, 0);
    this.ui?.sync(this.world);
    this.renderer.render(this.world);
  }

  clickUi(uiId: string): boolean {
    const ok = this.ui?.clickById(uiId) ?? false;
    if (ok) {
      this.world.stepFixed();
      this.renderer.syncWorld(this.world, 0);
      this.ui?.sync(this.world);
      this.renderer.render(this.world);
    }
    return ok;
  }

  attachToWindow(): void {
    if (typeof window !== 'undefined') {
      (window as unknown as Record<string, unknown>)['__SMITHARNESS_ENGINE__'] = this;
    }
  }

  detachFromWindow(): void {
    if (typeof window !== 'undefined') {
      const win = window as unknown as Record<string, unknown>;
      if (win['__SMITHARNESS_ENGINE__'] === this) {
        delete win['__SMITHARNESS_ENGINE__'];
      }
    }
  }
}
