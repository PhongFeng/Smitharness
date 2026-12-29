import type { AssetManifest, Vec3 } from '../schema/index.js';
import type { EntityRecord, World } from '../core/world.js';

export type DebugOverlayMode = 'none' | 'colliders' | 'bounds' | 'wireframe';

export interface RenderStats {
  fps: number;
  drawCalls: number;
  triangles: number;
}

export interface SceneRenderer {
  init(container: HTMLElement | null, world: World, assets: AssetManifest): Promise<void>;
  syncWorld(world: World, dtSec: number): void;
  render(world: World): void;
  setDebugMode(mode: DebugOverlayMode): void;
  getDebugMode(): DebugOverlayMode;
  projectEntityBBox(entity: EntityRecord): [number, number, number, number] | undefined;
  projectPoint(point: Vec3): [number, number] | undefined;
  getStats(): RenderStats;
  dispose(): void;
}
