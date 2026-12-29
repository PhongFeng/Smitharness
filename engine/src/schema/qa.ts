import { z } from 'zod';

export const StateAssertionSchema = z.object({
  entityId: z.string().min(1).optional(),
  field: z.string().min(1),
  op: z.enum(['eq', 'ne', 'gt', 'gte', 'lt', 'lte', 'exists', 'contains']),
  value: z.unknown().optional(),
});

export const QAStepSchema = z.discriminatedUnion('action', [
  z.object({
    action: z.literal('wait'),
    ms: z.number().int().min(10).max(15000).default(500),
  }),
  z.object({
    action: z.literal('click_rel'),
    x: z.number().min(0).max(1),
    y: z.number().min(0).max(1),
  }),
  z.object({
    action: z.literal('click_ui'),
    ui_id: z.string().min(1),
  }),
  z.object({
    action: z.literal('key_tap'),
    key: z.string().min(1),
    hold_ms: z.number().int().min(10).max(5000).default(120),
    repeat: z.number().int().min(1).max(30).default(1),
    gap_ms: z.number().int().min(10).max(3000).default(120),
  }),
  z.object({
    action: z.literal('key_hold'),
    key: z.string().min(1).optional(),
    keys: z.array(z.string().min(1)).optional(),
    ms: z.number().int().min(10).max(10000).default(500),
  }),
  z.object({
    action: z.literal('step_frames'),
    count: z.number().int().min(1).max(6000),
  }),
  z.object({
    action: z.literal('inject_state'),
    patch: z.record(z.string(), z.unknown()),
  }),
  z.object({
    action: z.literal('assert_state'),
    assertions: z.array(StateAssertionSchema).min(1),
  }),
  z.object({
    action: z.literal('screenshot'),
    name: z.string().min(1),
    diff_from: z.string().min(1).optional(),
    min_diff: z.number().nonnegative().optional(),
  }),
  z.object({
    action: z.literal('debug_screenshot'),
    name: z.string().min(1),
    mode: z.enum(['colliders', 'bounds', 'wireframe']).default('colliders'),
  }),
]);

export const QAScriptSchema = z.object({
  boot_wait_ms: z.number().int().min(200).max(30000).default(2500),
  steps: z.array(QAStepSchema).min(1),
});

export type QAStep = z.infer<typeof QAStepSchema>;
export type QAScript = z.infer<typeof QAScriptSchema>;
export type StateAssertion = z.infer<typeof StateAssertionSchema>;
