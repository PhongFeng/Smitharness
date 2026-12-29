import { z } from 'zod';

export const ModelAssetSchema = z.object({
  path: z.string().min(1),
  sourceExport: z.string().min(1).optional(),
  expectedHeightM: z.number().positive().optional(),
  animations: z.array(z.string().min(1)).default([]),
});

export const SpriteAssetSchema = z.object({
  path: z.string().min(1),
  sourceExport: z.string().min(1).optional(),
  width: z.number().int().positive().optional(),
  height: z.number().int().positive().optional(),
  pixelArt: z.boolean().default(false),
});

export const AtlasClipSchema = z.object({
  frames: z.array(z.number().int().nonnegative()).min(1),
  fps: z.number().positive().default(10),
  loop: z.boolean().default(true),
});

export const AtlasAssetSchema = z.object({
  path: z.string().min(1),
  frameWidth: z.number().int().positive(),
  frameHeight: z.number().int().positive(),
  columns: z.number().int().positive(),
  rows: z.number().int().positive(),
  pixelArt: z.boolean().default(false),
  clips: z.record(z.string().min(1), AtlasClipSchema).default({}),
});

export const AudioAssetSchema = z.object({
  path: z.string().min(1),
  sourceExport: z.string().min(1).optional(),
  bus: z.enum(['bgm', 'sfx', 'ui']).default('sfx'),
  loop: z.boolean().default(false),
  volume: z.number().min(0).max(2).default(1),
});

export const AssetManifestSchema = z.object({
  schemaVersion: z.literal(1).default(1),
  models: z.record(z.string().min(1), ModelAssetSchema).default({}),
  sprites: z.record(z.string().min(1), SpriteAssetSchema).default({}),
  atlases: z.record(z.string().min(1), AtlasAssetSchema).default({}),
  audio: z.record(z.string().min(1), AudioAssetSchema).default({}),
});

export type AssetManifest = z.infer<typeof AssetManifestSchema>;
export type AssetManifestInput = z.input<typeof AssetManifestSchema>;
