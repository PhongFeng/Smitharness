import type { Vec3 } from '../schema/index.js';
import { initRapier2D, Rapier2DPhysicsWorld } from './rapier2d.js';
import { initRapier3D, Rapier3DPhysicsWorld } from './rapier3d.js';
import type { PhysicsWorld } from './types.js';

export async function createPhysicsWorld(
  physicsSpace: '2d' | '3d',
  gravity?: Vec3,
): Promise<PhysicsWorld> {
  if (physicsSpace === '2d') {
    await initRapier2D();
    return new Rapier2DPhysicsWorld(gravity ? [gravity[0], gravity[1]] : [0, -18]);
  }
  await initRapier3D();
  return new Rapier3DPhysicsWorld(gravity ?? [0, -9.81, 0]);
}
