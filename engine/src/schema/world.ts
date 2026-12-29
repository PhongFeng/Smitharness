import { z } from 'zod';
import { ColorHexSchema, SpaceModeSchema, Vec2Schema, Vec3Schema } from './config.js';

export const Transform3DSchema = z.object({
  position: Vec3Schema.default([0, 0, 0]),
  rotationDeg: Vec3Schema.default([0, 0, 0]),
  scale: Vec3Schema.default([1, 1, 1]),
});

export const Transform2DSchema = z.object({
  x: z.number().finite().default(0),
  y: z.number().finite().default(0),
  rotDeg: z.number().finite().default(0),
  sx: z.number().finite().default(1),
  sy: z.number().finite().default(1),
  layer: z.number().int().default(0),
  zOrder: z.number().int().default(0),
});

export const VisualComponentSchema = z.discriminatedUnion('kind', [
  z.object({
    kind: z.literal('sprite'),
    spriteId: z.string().min(1),
    size: Vec2Schema.default([1, 1]),
    color: ColorHexSchema.default('#ffffff'),
    flipX: z.boolean().default(false),
    flipY: z.boolean().default(false),
    billboard: z.boolean().default(false),
  }),
  z.object({
    kind: z.literal('spriteAnimator'),
    atlasId: z.string().min(1),
    clip: z.string().min(1),
    size: Vec2Schema.default([1, 1]),
    color: ColorHexSchema.default('#ffffff'),
    flipX: z.boolean().default(false),
    billboard: z.boolean().default(false),
  }),
  z.object({
    kind: z.literal('shape2d'),
    shape: z.enum(['rect', 'circle']),
    size: Vec2Schema.default([1, 1]),
    color: ColorHexSchema.default('#38bdf8'),
  }),
  z.object({
    kind: z.literal('tilemap'),
    tileSize: z.number().positive().default(1),
    width: z.number().int().positive(),
    height: z.number().int().positive(),
    tiles: z.array(z.number().int()),
    palette: z.record(z.string(), ColorHexSchema).default({ '1': '#475569' }),
    solidTiles: z.array(z.number().int()).default([1]),
  }),
  z.object({
    kind: z.literal('mesh'),
    modelId: z.string().min(1),
    clip: z.string().min(1).optional(),
    loop: z.boolean().default(true),
    castShadow: z.boolean().default(true),
    receiveShadow: z.boolean().default(true),
  }),
  z.object({
    kind: z.literal('primitive3d'),
    shape: z.enum(['box', 'sphere', 'capsule', 'cylinder', 'plane']),
    size: Vec3Schema.default([1, 1, 1]),
    color: ColorHexSchema.default('#38bdf8'),
    roughness: z.number().min(0).max(1).default(0.65),
    metalness: z.number().min(0).max(1).default(0.1),
    castShadow: z.boolean().default(true),
    receiveShadow: z.boolean().default(true),
  }),
]);

export const ColliderShapeSchema = z.discriminatedUnion('shape', [
  z.object({
    shape: z.literal('box'),
    halfExtents: Vec3Schema,
  }),
  z.object({
    shape: z.literal('sphere'),
    radius: z.number().positive(),
  }),
  z.object({
    shape: z.literal('capsule'),
    halfHeight: z.number().positive(),
    radius: z.number().positive(),
  }),
  z.object({
    shape: z.literal('box2d'),
    halfExtents: Vec2Schema,
  }),
  z.object({
    shape: z.literal('circle2d'),
    radius: z.number().positive(),
  }),
]);

export const PhysicsComponentSchema = z.object({
  bodyType: z.enum(['static', 'dynamic', 'kinematic']).default('static'),
  collider: ColliderShapeSchema,
  sensor: z.boolean().default(false),
  mass: z.number().positive().optional(),
  friction: z.number().min(0).max(2).default(0.6),
  restitution: z.number().min(0).max(1).default(0),
  lockRotation: z.boolean().default(true),
  offset: Vec3Schema.default([0, 0, 0]),
  ignoreBoundsMismatch: z.boolean().default(false),
});

export const EntitySpecSchema = z.object({
  id: z.string().min(1),
  prefab: z.string().min(1).optional(),
  tags: z.array(z.string().min(1)).default([]),
  transform: Transform3DSchema.optional(),
  transform2d: Transform2DSchema.optional(),
  visual: VisualComponentSchema.optional(),
  physics: PhysicsComponentSchema.optional(),
  state: z.record(z.string(), z.unknown()).default({}),
});

export const PrefabSchema = z.object({
  schemaVersion: z.literal(1).default(1),
  id: z.string().min(1),
  tags: z.array(z.string().min(1)).default([]),
  transform: Transform3DSchema.optional(),
  transform2d: Transform2DSchema.optional(),
  visual: VisualComponentSchema.optional(),
  physics: PhysicsComponentSchema.optional(),
  state: z.record(z.string(), z.unknown()).default({}),
});

export const CameraConfigSchema = z.object({
  mode: z.enum(['orthographic', 'perspective']).optional(),
  position: Vec3Schema.default([0, 6, 12]),
  lookAt: Vec3Schema.default([0, 0, 0]),
  fov: z.number().min(20).max(120).default(55),
  orthoSize: z.number().positive().default(10),
  followEntityId: z.string().min(1).optional(),
  followOffset: Vec3Schema.optional(),
});

export const EnvironmentConfigSchema = z.object({
  backgroundColor: ColorHexSchema.default('#0f172a'),
  ambientColor: ColorHexSchema.default('#cbd5e1'),
  ambientIntensity: z.number().min(0).max(5).default(0.8),
  sunColor: ColorHexSchema.default('#fff7ed'),
  sunIntensity: z.number().min(0).max(10).default(1.4),
  sunDirection: Vec3Schema.default([6, 12, 8]),
  fogColor: ColorHexSchema.optional(),
  fogNear: z.number().positive().optional(),
  fogFar: z.number().positive().optional(),
});

export const WorldSchema = z.object({
  schemaVersion: z.literal(1).default(1),
  id: z.string().min(1),
  space: SpaceModeSchema.optional(),
  physicsSpace: z.enum(['2d', '3d']).optional(),
  camera: CameraConfigSchema.default({}),
  environment: EnvironmentConfigSchema.default({}),
  entities: z.array(EntitySpecSchema).default([]),
});

export type Transform3D = z.infer<typeof Transform3DSchema>;
export type Transform2D = z.infer<typeof Transform2DSchema>;
export type VisualComponent = z.infer<typeof VisualComponentSchema>;
export type PhysicsComponent = z.infer<typeof PhysicsComponentSchema>;
export type EntitySpec = z.infer<typeof EntitySpecSchema>;
export type PrefabSpec = z.infer<typeof PrefabSchema>;
export type WorldSpec = z.infer<typeof WorldSchema>;
