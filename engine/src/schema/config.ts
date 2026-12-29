import { z } from 'zod';

export const SpaceModeSchema = z.enum(['2d', '3d', '2.5d']);
export type SpaceMode = z.infer<typeof SpaceModeSchema>;

export const Vec2Schema = z.tuple([z.number().finite(), z.number().finite()]);
export type Vec2 = z.infer<typeof Vec2Schema>;

export const Vec3Schema = z.tuple([
  z.number().finite(),
  z.number().finite(),
  z.number().finite(),
]);
export type Vec3 = z.infer<typeof Vec3Schema>;

export const ColorHexSchema = z
  .string()
  .regex(/^#([0-9a-fA-F]{6}|[0-9a-fA-F]{8})$/, 'Expected hex color (#RRGGBB or #RRGGBBAA)');

export const EngineBudgetsSchema = z.object({
  maxBundleMb: z.number().positive().default(25),
  maxDrawCalls: z.number().int().positive().default(180),
  maxEntities: z.number().int().positive().default(2000),
});

export const EngineConfigSchema = z.object({
  schemaVersion: z.literal(1).default(1),
  name: z.string().min(1),
  slug: z.string().min(1),
  space: SpaceModeSchema.default('3d'),
  fixedDt: z.number().positive().max(0.1).default(1 / 60),
  seed: z.number().int().default(42),
  initialWorld: z.string().min(1).default('main'),
  initialUi: z.string().min(1).optional(),
  resolution: z
    .object({
      width: z.number().int().min(320).default(1280),
      height: z.number().int().min(240).default(720),
    })
    .default({ width: 1280, height: 720 }),
  pixelsPerUnit: z.number().positive().default(32),
  pixelArt: z.boolean().default(false),
  gravity: Vec3Schema.optional(),
  budgets: EngineBudgetsSchema.default({}),
});

export type EngineConfig = z.infer<typeof EngineConfigSchema>;
export type EngineConfigInput = z.input<typeof EngineConfigSchema>;
