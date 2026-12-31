import RAPIER from '@dimforge/rapier2d-compat';
import type { EntityRecord } from '../core/world.js';
import { degToRad, radToDeg } from '../core/transform.js';
import type { Vec3 } from '../schema/index.js';
import type { CollisionEvent, PhysicsWorld, RaycastHit } from './types.js';

let rapier2dReady: Promise<void> | null = null;

export async function initRapier2D(): Promise<void> {
  if (!rapier2dReady) {
    rapier2dReady = RAPIER.init().catch((err) => {
      rapier2dReady = null;
      throw err;
    });
  }
  await rapier2dReady;
}

export class Rapier2DPhysicsWorld implements PhysicsWorld {
  readonly space = '2d' as const;
  private world: RAPIER.World;
  private eventQueue: RAPIER.EventQueue;
  private bodies = new Map<string, RAPIER.RigidBody>();
  private entityOffsets = new Map<string, Vec3>();
  private colliderToEntity = new Map<number, string>();
  private entityColliders = new Map<string, number[]>();
  private collisions: CollisionEvent[] = [];
  private disposed = false;

  constructor(gravity: [number, number] = [0, -18]) {
    this.world = new RAPIER.World({ x: gravity[0], y: gravity[1] });
    this.eventQueue = new RAPIER.EventQueue(true);
  }

  registerEntity(entity: EntityRecord): void {
    if (this.disposed) return;
    // Support automatic solid tilemap colliders in 2D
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
    bodyDesc.setTranslation(pos[0] + phys.offset[0], pos[1] + phys.offset[1]);
    bodyDesc.setRotation(degToRad(entity.transform.rotationDeg[2]));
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
    const half = tm.tileSize * 0.5;
    const handles: number[] = [];

    for (let row = 0; row < tm.height; row++) {
      for (let col = 0; col < tm.width; col++) {
        const val = tm.tiles[row * tm.width + col] ?? 0;
        if (!solid.has(val)) continue;
        const cx = ox + col * tm.tileSize + half;
        const cy = oy - row * tm.tileSize - half;
        const colDesc = RAPIER.ColliderDesc.cuboid(half, half)
          .setTranslation(cx, cy)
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
      case 'box2d':
        return RAPIER.ColliderDesc.cuboid(c.halfExtents[0], c.halfExtents[1]);
      case 'circle2d':
        return RAPIER.ColliderDesc.ball(c.radius);
      case 'box':
        return RAPIER.ColliderDesc.cuboid(c.halfExtents[0], c.halfExtents[1]);
      case 'sphere':
        return RAPIER.ColliderDesc.ball(c.radius);
      case 'capsule':
        return RAPIER.ColliderDesc.capsule(c.halfHeight, c.radius);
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
    body.setTranslation({ x: pos[0] + off[0], y: pos[1] + off[1] }, true);
  }

  setLinearVelocity(entityId: string, vel: Vec3): void {
    if (this.disposed) return;
    const body = this.bodies.get(entityId);
    if (!body) return;
    body.setLinvel({ x: vel[0], y: vel[1] }, true);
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
      });
      body.setNextKinematicRotation(degToRad(e.transform.rotationDeg[2]));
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
      if (!rec.physics.lockRotation) {
        rec.transform.rotationDeg[2] = radToDeg(body.rotation());
      }
      rec.velocity[0] = v.x;
      rec.velocity[1] = v.y;
    }
  }

  raycast(origin: Vec3, direction: Vec3, maxToi: number, excludeEntityId?: string): RaycastHit | null {
    if (this.disposed) return null;
    const ray = new RAPIER.Ray({ x: origin[0], y: origin[1] }, { x: direction[0], y: direction[1] });
    const excludeBody = excludeEntityId ? this.bodies.get(excludeEntityId) : undefined;
    const hit = this.world.castRay(ray, maxToi, true, undefined, undefined, undefined, excludeBody);
    if (!hit) return null;
    const entityId = this.colliderToEntity.get(hit.collider.handle);
    if (!entityId) return null;
    const pt = ray.pointAt(hit.timeOfImpact);
    return { entityId, toi: hit.timeOfImpact, point: [pt.x, pt.y, origin[2]] };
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
