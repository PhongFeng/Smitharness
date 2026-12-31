import type {
  EngineConfig,
  EntitySpec,
  PhysicsComponent,
  PrefabSpec,
  SpaceMode,
  Vec3,
  VisualComponent,
  WorldSpec,
} from '../schema/index.js';
import type { PhysicsWorld } from '../physics/types.js';
import { EventBus } from './events.js';
import { InputState } from './input.js';
import { SeededRng } from './prng.js';
import { assertFiniteTransform, normalizeTransform, type CanonicalTransform } from './transform.js';

export interface EntityRecord {
  id: string;
  prefab?: string;
  tags: Set<string>;
  transform: CanonicalTransform;
  velocity: Vec3;
  visual?: VisualComponent;
  physics?: PhysicsComponent;
  state: Record<string, unknown>;
  visible: boolean;
}

export interface GameSystem {
  name: string;
  init?(world: World): void;
  update(world: World, dt: number): void;
  dispose?(world: World): void;
}

export interface WorldOptions {
  config: EngineConfig;
  worldSpec: WorldSpec;
  prefabs?: Record<string, PrefabSpec>;
  physics?: PhysicsWorld;
  systems?: GameSystem[];
}

export class World {
  readonly config: EngineConfig;
  readonly spec: WorldSpec;
  readonly space: SpaceMode;
  readonly physicsSpace: '2d' | '3d';
  readonly rng: SeededRng;
  readonly events = new EventBus();
  readonly input = new InputState();
  readonly physics?: PhysicsWorld;
  readonly gameState: Record<string, unknown> = {};

  private entities = new Map<string, EntityRecord>();
  private prefabs = new Map<string, PrefabSpec>();
  private systems: GameSystem[] = [];
  private tickCount = 0;
  private elapsedSec = 0;
  private accumulator = 0;
  private disposed = false;

  constructor(opts: WorldOptions) {
    this.config = opts.config;
    this.spec = opts.worldSpec;
    this.space = opts.worldSpec.space ?? opts.config.space;
    this.physicsSpace = opts.worldSpec.physicsSpace ?? (this.space === '2d' ? '2d' : '3d');
    this.rng = new SeededRng(opts.config.seed);
    this.physics = opts.physics;

    if (opts.prefabs) {
      for (const [k, pf] of Object.entries(opts.prefabs)) {
        this.prefabs.set(k, pf);
      }
    }

    for (const spec of opts.worldSpec.entities) {
      this.spawn(spec);
    }

    for (const sys of opts.systems ?? []) {
      this.addSystem(sys);
    }
  }

  get tick(): number {
    return this.tickCount;
  }

  get timeSec(): number {
    return this.elapsedSec;
  }

  get isDisposed(): boolean {
    return this.disposed;
  }

  addSystem(system: GameSystem): void {
    this.systems.push(system);
    system.init?.(this);
  }

  spawn(spec: EntitySpec): EntityRecord {
    if (this.entities.size >= this.config.budgets.maxEntities) {
      throw new Error(`Entity budget exceeded (${this.config.budgets.maxEntities})`);
    }
    if (this.entities.has(spec.id)) {
      throw new Error(`Duplicate entity id "${spec.id}"`);
    }
    const pf = spec.prefab ? this.prefabs.get(spec.prefab) : undefined;
    if (spec.prefab && !pf) {
      throw new Error(`Unknown prefab "${spec.prefab}" referenced by entity "${spec.id}"`);
    }

    const transform = normalizeTransform(
      spec.transform ?? pf?.transform,
      spec.transform2d ?? pf?.transform2d,
    );
    assertFiniteTransform(spec.id, transform);

    const visual = spec.visual ?? pf?.visual;
    const physics = spec.physics ?? pf?.physics;
    const mergedTags = new Set<string>([...(pf?.tags ?? []), ...(spec.tags ?? [])]);
    const mergedState: Record<string, unknown> = {
      ...(pf?.state ? structuredClone(pf.state) : {}),
      ...(spec.state ? structuredClone(spec.state) : {}),
    };

    const rec: EntityRecord = {
      id: spec.id,
      prefab: spec.prefab,
      tags: mergedTags,
      transform,
      velocity: [0, 0, 0],
      visual: visual ? structuredClone(visual) : undefined,
      physics: physics ? structuredClone(physics) : undefined,
      state: mergedState,
      visible: true,
    };

    this.entities.set(rec.id, rec);
    this.physics?.registerEntity(rec);
    return rec;
  }

  despawn(entityId: string): boolean {
    const rec = this.entities.get(entityId);
    if (!rec) return false;
    this.physics?.unregisterEntity(entityId);
    this.entities.delete(entityId);
    return true;
  }

  getEntity(entityId: string): EntityRecord | undefined {
    return this.entities.get(entityId);
  }

  allEntities(): EntityRecord[] {
    return Array.from(this.entities.values());
  }

  queryByTag(tag: string): EntityRecord[] {
    const out: EntityRecord[] = [];
    for (const e of this.entities.values()) {
      if (e.tags.has(tag)) out.push(e);
    }
    return out;
  }

  setVelocity(entityId: string, velocity: Vec3): void {
    const rec = this.entities.get(entityId);
    if (!rec) return;
    rec.velocity = [velocity[0], velocity[1], velocity[2]];
    this.physics?.setLinearVelocity(entityId, rec.velocity);
  }

  teleport(entityId: string, pos: Vec3): void {
    const rec = this.entities.get(entityId);
    if (!rec) return;
    rec.transform.position = [pos[0], pos[1], pos[2]];
    assertFiniteTransform(entityId, rec.transform);
    this.physics?.setPosition(entityId, rec.transform.position);
  }

  injectState(patch: Record<string, unknown>): void {
    for (const [key, value] of Object.entries(patch)) {
      if (key === '__entities' && value && typeof value === 'object') {
        for (const [eid, ePatch] of Object.entries(value as Record<string, unknown>)) {
          const rec = this.entities.get(eid);
          if (!rec || !ePatch || typeof ePatch !== 'object') continue;
          const p = ePatch as Record<string, unknown>;
          if (Array.isArray(p['position']) && p['position'].length === 3) {
            this.teleport(eid, [
              Number(p['position'][0]),
              Number(p['position'][1]),
              Number(p['position'][2]),
            ]);
          }
          if (p['state'] && typeof p['state'] === 'object') {
            Object.assign(rec.state, p['state']);
          }
        }
      } else {
        this.gameState[key] = value;
      }
    }
  }

  /** Advance exactly one fixed simulation tick. */
  stepFixed(dt: number = this.config.fixedDt): void {
    if (this.disposed) {
      throw new Error('Cannot step a disposed World');
    }

    for (const action of this.input.consumeActions()) {
      this.events.emit('ui:action', { action }, this.tickCount);
    }

    for (const sys of this.systems) {
      sys.update(this, dt);
    }

    if (this.physics) {
      this.physics.syncKinematicToPhysics(this.allEntities());
      this.physics.step(dt);
      this.physics.syncPhysicsToEntities(this.entities);
      for (const col of this.physics.drainCollisions()) {
        this.events.emit(
          col.sensor ? 'physics:sensor' : 'physics:collision',
          {
            entityA: col.entityA,
            entityB: col.entityB,
            started: col.started,
            sensor: col.sensor,
          },
          this.tickCount,
        );
      }
    } else {
      // Lightweight kinematic fallback when running pure ECS without physics
      for (const rec of this.entities.values()) {
        rec.transform.position[0] += rec.velocity[0] * dt;
        rec.transform.position[1] += rec.velocity[1] * dt;
        rec.transform.position[2] += rec.velocity[2] * dt;
      }
    }

    for (const rec of this.entities.values()) {
      assertFiniteTransform(rec.id, rec.transform);
    }

    this.tickCount += 1;
    this.elapsedSec = Number((this.elapsedSec + dt).toFixed(6));
    this.input.endTick();
  }

  /** Advance fixed-timestep accumulator from real frame delta time (clamped to avoid spiral of death). */
  advanceFrame(frameDtSec: number, maxSubSteps = 5): number {
    const clamped = Math.min(Math.max(frameDtSec, 0), this.config.fixedDt * maxSubSteps);
    this.accumulator += clamped;
    let steps = 0;
    while (this.accumulator + 1e-9 >= this.config.fixedDt && steps < maxSubSteps) {
      this.stepFixed(this.config.fixedDt);
      this.accumulator -= this.config.fixedDt;
      steps += 1;
    }
    return steps;
  }

  dispose(): void {
    if (this.disposed) return;
    for (const sys of this.systems) {
      sys.dispose?.(this);
    }
    this.physics?.dispose();
    this.events.clear();
    this.input.reset();
    this.entities.clear();
    this.disposed = true;
  }
}
