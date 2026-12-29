import type { AssetManifest, Vec3 } from '../schema/index.js';
import type { EntityRecord, World } from '../core/world.js';
import type { DebugOverlayMode, RenderStats, SceneRenderer } from './types.js';

export class NullRenderer implements SceneRenderer {
  private debugMode: DebugOverlayMode = 'none';
  private width = 1280;
  private height = 720;

  async init(_container: HTMLElement | null, world: World, _assets: AssetManifest): Promise<void> {
    this.width = world.config.resolution.width;
    this.height = world.config.resolution.height;
  }

  syncWorld(_world: World, _dtSec: number): void {
    // No-op for headless runs
  }

  render(_world: World): void {
    // No-op for headless runs
  }

  setDebugMode(mode: DebugOverlayMode): void {
    this.debugMode = mode;
  }

  getDebugMode(): DebugOverlayMode {
    return this.debugMode;
  }

  projectEntityBBox(entity: EntityRecord): [number, number, number, number] | undefined {
    const cx = Math.round(this.width * 0.5 + entity.transform.position[0] * 32);
    const cy = Math.round(this.height * 0.5 - entity.transform.position[1] * 32);
    return [cx - 16, cy - 16, 32, 32];
  }

  projectPoint(point: Vec3): [number, number] | undefined {
    return [
      Math.round(this.width * 0.5 + point[0] * 32),
      Math.round(this.height * 0.5 - point[1] * 32),
    ];
  }

  getStats(): RenderStats {
    return { fps: 60, drawCalls: 0, triangles: 0 };
  }

  dispose(): void {
    this.debugMode = 'none';
  }
}
