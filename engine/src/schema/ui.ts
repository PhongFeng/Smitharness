import { z } from 'zod';

export interface UINodeSpec {
  id: string;
  kind: 'panel' | 'row' | 'column' | 'label' | 'button' | 'bar' | 'spacer';
  text?: string;
  bind?: string;
  action?: string;
  maxBind?: string;
  maxValue?: number;
  visibleWhen?: string;
  style?: Record<string, string | number>;
  children?: UINodeSpec[];
}

export const UINodeSchema: z.ZodType<UINodeSpec> = z.lazy(() =>
  z.object({
    id: z.string().min(1),
    kind: z.enum(['panel', 'row', 'column', 'label', 'button', 'bar', 'spacer']),
    text: z.string().optional(),
    bind: z.string().optional(),
    action: z.string().optional(),
    maxBind: z.string().optional(),
    maxValue: z.number().positive().optional(),
    visibleWhen: z.string().optional(),
    style: z.record(z.string(), z.union([z.string(), z.number()])).optional(),
    children: z.array(UINodeSchema).optional(),
  }),
);

export const UIScreenSchema = z.object({
  schemaVersion: z.literal(1).default(1),
  id: z.string().min(1),
  theme: z
    .object({
      fontFamily: z.string().default('system-ui, -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif'),
      accentColor: z.string().default('#38bdf8'),
      panelBg: z.string().default('rgba(15, 23, 42, 0.78)'),
      textColor: z.string().default('#f8fafc'),
    })
    .default({}),
  root: UINodeSchema,
});

export type UIScreenSpec = z.infer<typeof UIScreenSchema>;
