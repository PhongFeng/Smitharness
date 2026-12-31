import RAPIER from '@dimforge/rapier3d-compat';
import type { EntityRecord } from '../core/world.js';
import { degToRad, radToDeg } from '../core/transform.js';
import type { Vec3 } from '../schema/index.js';
import type { CollisionEvent, PhysicsWorld, RaycastHit } from './types.js';

let rapier3dReady: Promise<void> | null = null;

function eulerDegToQuat(rotDeg: Vec3): { x: number; y: number; z: number; w: number } {
  const hx = degToRad(rotDeg[0]) * 0.5;
  const hy = degToRad(rotDeg[1]) * 0.5;
  const hz = degToRad(rotDeg[2]) * 0.5;
  const cx = Math.cos(hx);
  const sx = Math.sin(hx);
  const cy = Math.cos(hy);
  const sy = Math.sin(hy);
  const cz = Math.cos(hz);
  const sz = Math.sin(hz);
  return {
    x: sx * cy * cz + cx * sy * sz,
    y: cx * sy * cz - sx * cy * sz,
    z: cx * cy * sz + sx * sy * cz,
    w: cx * cy * cz - sx * sy * sz,
  };
}

function quatToEulerDeg(q: { x: number; y: number; z: number; w: number }): Vec3 {
  const sinrCosp = 2 * (q.w * q.x + q.y * q.z);
  const cosrCosp = 1 - 2 * (q.x * q.x + q.y * q.y);
  const rx = Math.atan2(sinrCosp, cosrCosp);
  const sinp = Math.max(-1, Math.min(1, 2 * (q.w * q.y - q.z * q.x)));
  const ry = Math.asin(sinp);
  const sinyCosp = 2 * (q.w * q.z + q.x * q.y);
  const cosyCosp = 1 - 2 * (q.y * q.y + q.z * q.z);
  const rz = Math.atan2(sinyCosp, cosyCosp);
  return [radToDeg(rx), radToDeg(ry), radToDeg(rz)];
}

export async function initRapier3D(): Promise<void> {
  if (!rapier3dReady) {
    rapier3dReady = RAPIER.init().catch((err) => {
      rapier3dReady = null;
      throw err;
    });
  }
  await rapier3dReady;
}

export class Rapier3DPhysicsWorld implements PhysicsWorld {
  readonly space = '3d' as const;
  private world: RAPIER.World;
  private eventQueue: RAPIER.EventQueue;
  private bodies = new Map<string, RAPIER.RigidBody>();
  private entityOffsets = new Map<string, Vec3>();
  private colliderToEntity = new Map<number, string>();
  private entityColliders = new Map<string, number[]>();
  private collisions: CollisionEvent[] = [];
  private disposed = false;

  constructor(gravity: Vec3 = [0, -9.81, 0]) {
    this.world = new RAPIER.World({ x: gravity[0], y: gravity[1], z: gravity[2] });
    this.eventQueue = new RAPIER.EventQueue(true);
  }

  registerEntity(entity: EntityRecord): void {
    if (this.disposed) return;
    if (entity.visual?.kind === 'tilemap') {
      this.registerTilemapColliders(entity);
      return;
    }
    const phys = entity.physics;
    if (!phys) return;

    const pos = entity.transform.position;
    let bodyDesc: RAPIER.RigidBodyDesc;
    if (phys.bodyType === 'dynamic') {
      bodyDesc = RAPIER.RigidBodyDesc.dynamic();
    } else if (phys.bodyType === 'kinematic') {
      bodyDesc = RAPIER.RigidBodyDesc.kinematicPositionBased();
    } else {
      bodyDesc = RAPIER.RigidBodyDesc.fixed();
    }
    bodyDesc.setTranslation(
      pos[0] + phys.offset[0],
      pos[1] + phys.offset[1],
      pos[2] + phys.offset[2],
    );
    bodyDesc.setRotation(eulerDegToQuat(entity.transform.rotationDeg));
    if (phys.lockRotation) {
      bodyDesc.lockRotations();
    }

    const body = this.world.createRigidBody(bodyDesc);
    const colDesc = this.makeColliderDesc(phys);
    colDesc.setSensor(phys.sensor);
    colDesc.setFriction(phys.friction);
    colDesc.setRestitution(phys.restitution);
    if (phys.bodyType === 'dynamic' && phys.mass !== undefined && phys.mass > 0) {
      colDesc.setMass(phys.mass);
    }
    colDesc.setActiveEvents(RAPIER.ActiveEvents.COLLISION_EVENTS);

    const collider = this.world.createCollider(colDesc, body);
    this.bodies.set(entity.id, body);
    this.entityOffsets.set(entity.id, [phys.offset[0], phys.offset[1], phys.offset[2]]);
    this.colliderToEntity.set(collider.handle, entity.id);
    this.entityColliders.set(entity.id, [collider.handle]);
  }

  private registerTilemapColliders(entity: EntityRecord): void {
    if (entity.visual?.kind !== 'tilemap') return;
    const tm = entity.visual;
    const solid = new Set(tm.solidTiles);
    const ox = entity.transform.position[0];
    const oy = entity.transform.position[1];
    const oz = entity.transform.position[2];
    const half = tm.tileSize * 0.5;
    const handles: number[] = [];

    for (let row = 0; row < tm.height; row++) {
      for (let col = 0; col < tm.width; col++) {
        const val = tm.tiles[row * tm.width + col] ?? 0;
        if (!solid.has(val)) continue;
        const cx = ox + col * tm.tileSize + half;
        const cy = oy - row * tm.tileSize - half;
        const colDesc = RAPIER.ColliderDesc.cuboid(half, half, 0.5)
          .setTranslation(cx, cy, oz)
          .setActiveEvents(RAPIER.ActiveEvents.COLLISION_EVENTS);
        const collider = this.world.createCollider(colDesc);
        this.colliderToEntity.set(collider.handle, entity.id);
        handles.push(collider.handle);
      }
    }
    this.entityColliders.set(entity.id, handles);
  }

  private makeColliderDesc(phys: NonNullable<EntityRecord['physics']>): RAPIER.ColliderDesc {
    const c = phys.collider;
    switch (c.shape) {
      case 'box':
        return RAPIER.ColliderDesc.cuboid(c.halfExtents[0], c.halfExtents[1], c.halfExtents[2]);
      case 'sphere':
        return RAPIER.ColliderDesc.ball(c.radius);
      case 'capsule':
        return RAPIER.ColliderDesc.capsule(c.halfHeight, c.radius);
      case 'box2d':
        return RAPIER.ColliderDesc.cuboid(c.halfExtents[0], c.halfExtents[1], 0.25);
      case 'circle2d':
        return RAPIER.ColliderDesc.ball(c.radius);
    }
  }

  unregisterEntity(entityId: string): void {
    if (this.disposed) return;
    const body = this.bodies.get(entityId);
    const handles = this.entityColliders.get(entityId) ?? [];
    for (const h of handles) {
      this.colliderToEntity.delete(h);
      if (!body) {
        const col = this.world.getCollider(h);
        if (col) this.world.removeCollider(col, false);
      }
    }
    if (body) {
      this.world.removeRigidBody(body);
      this.bodies.delete(entityId);
    }
    this.entityOffsets.delete(entityId);
    this.entityColliders.delete(entityId);
  }

  setPosition(entityId: string, pos: Vec3): void {
    if (this.disposed) return;
    const body = this.bodies.get(entityId);
    if (!body) return;
    const off = this.entityOffsets.get(entityId) ?? [0, 0, 0];
    body.setTranslation({ x: pos[0] + off[0], y: pos[1] + off[1], z: pos[2] + off[2] }, true);
  }

  setLinearVelocity(entityId: string, vel: Vec3): void {
    if (this.disposed) return;
    const body = this.bodies.get(entityId);
    if (!body) return;
    body.setLinvel({ x: vel[0], y: vel[1], z: vel[2] }, true);
  }

  syncKinematicToPhysics(entities: EntityRecord[]): void {
    if (this.disposed) return;
    for (const e of entities) {
      if (e.physics?.bodyType !== 'kinematic') continue;
      const body = this.bodies.get(e.id);
      if (!body) continue;
      body.setNextKinematicTranslation({
        x: e.transform.position[0] + e.physics.offset[0],
        y: e.transform.position[1] + e.physics.offset[1],
        z: e.transform.position[2] + e.physics.offset[2],
      });
      body.setNextKinematicRotation(eulerDegToQuat(e.transform.rotationDeg));
    }
  }

  step(dt: number): void {
    if (this.disposed) return;
    this.world.timestep = dt;
    this.world.step(this.eventQueue);
    this.eventQueue.drainCollisionEvents((h1, h2, started) => {
      const a = this.colliderToEntity.get(h1);
      const b = this.colliderToEntity.get(h2);
      if (!a || !b || a === b) return;
      const c1 = this.world.getCollider(h1);
      const c2 = this.world.getCollider(h2);
      const sensor = Boolean(c1?.isSensor() || c2?.isSensor());
      this.collisions.push({ entityA: a, entityB: b, started, sensor });
    });
  }

  syncPhysicsToEntities(entities: Map<string, EntityRecord>): void {
    if (this.disposed) return;
    for (const [id, body] of this.bodies.entries()) {
      const rec = entities.get(id);
      if (!rec || !rec.physics || rec.physics.bodyType === 'static') continue;
      const t = body.translation();
      const v = body.linvel();
      rec.transform.position[0] = t.x - rec.physics.offset[0];
      rec.transform.position[1] = t.y - rec.physics.offset[1];
      rec.transform.position[2] = t.z - rec.physics.offset[2];
      if (!rec.physics.lockRotation) {
        rec.transform.rotationDeg = quatToEulerDeg(body.rotation());
      }
      rec.velocity[0] = v.x;
      rec.velocity[1] = v.y;
      rec.velocity[2] = v.z;
    }
  }

  raycast(origin: Vec3, direction: Vec3, maxToi: number, excludeEntityId?: string): RaycastHit | null {
    if (this.disposed) return null;
    const ray = new RAPIER.Ray(
      { x: origin[0], y: origin[1], z: origin[2] },
      { x: direction[0], y: direction[1], z: direction[2] },
    );
    const excludeBody = excludeEntityId ? this.bodies.get(excludeEntityId) : undefined;
    const hit = this.world.castRay(ray, maxToi, true, undefined, undefined, undefined, excludeBody);
    if (!hit) return null;
    const entityId = this.colliderToEntity.get(hit.collider.handle);
    if (!entityId) return null;
    const pt = ray.pointAt(hit.timeOfImpact);
    return { entityId, toi: hit.timeOfImpact, point: [pt.x, pt.y, pt.z] };
  }

  drainCollisions(): CollisionEvent[] {
    const out = this.collisions;
    this.collisions = [];
    return out;
  }

  activeBodyCount(): number {
    return this.bodies.size;
  }

  dispose(): void {
    if (this.disposed) return;
    this.eventQueue.free();
    this.world.free();
    this.bodies.clear();
    this.entityOffsets.clear();
    this.colliderToEntity.clear();
    this.entityColliders.clear();
    this.collisions = [];
    this.disposed = true;
  }
}
