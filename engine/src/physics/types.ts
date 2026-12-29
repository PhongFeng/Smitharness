import type { Vec3 } from '../schema/index.js';
import type { EntityRecord } from '../core/world.js';

export interface CollisionEvent {
  entityA: string;
  entityB: string;
  started: boolean;
  sensor: boolean;
}

export interface RaycastHit {
  entityId: string;
  toi: number;
  point: Vec3;
}

export interface PhysicsWorld {
  readonly space: '2d' | '3d';
  registerEntity(entity: EntityRecord): void;
  unregisterEntity(entityId: string): void;
  setPosition(entityId: string, pos: Vec3): void;
  setLinearVelocity(entityId: string, vel: Vec3): void;
  syncKinematicToPhysics(entities: EntityRecord[]): void;
  step(dt: number): void;
  syncPhysicsToEntities(entities: Map<string, EntityRecord>): void;
  raycast(origin: Vec3, direction: Vec3, maxToi: number, excludeEntityId?: string): RaycastHit | null;
  drainCollisions(): CollisionEvent[];
  activeBodyCount(): number;
  dispose(): void;
}
