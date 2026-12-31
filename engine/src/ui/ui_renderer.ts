import type { UINodeSpec, UIScreenSpec } from '../schema/index.js';
import type { World } from '../core/world.js';

export interface UIRectSnapshot {
  id: string;
  kind: UINodeSpec['kind'];
  text?: string;
  visible: boolean;
  enabled: boolean;
  rect: [number, number, number, number];
}

const UNITLESS_CSS_PROPS = new Set([
  'opacity',
  'zIndex',
  'flex',
  'flexGrow',
  'flexShrink',
  'fontWeight',
  'lineHeight',
  'order',
  'aspectRatio',
]);

function resolveBinding(state: Record<string, unknown>, path?: string): unknown {
  if (!path) return undefined;
  const parts = path.split('.');
  let cur: unknown = state;
  for (const part of parts) {
    if (cur && typeof cur === 'object' && Object.prototype.hasOwnProperty.call(cur, part)) {
      cur = (cur as Record<string, unknown>)[part];
    } else {
      return undefined;
    }
  }
  return cur;
}

export function evaluateVisibleWhen(state: Record<string, unknown>, expr?: string): boolean {
  if (!expr) return true;
  const trimmed = expr.trim();
  if (trimmed.includes('==')) {
    const [lhs = '', rhs = ''] = trimmed.split('==').map((s) => s.trim());
    const val = resolveBinding(state, lhs);
    return String(val) === rhs.replace(/^['"]|['"]$/g, '');
  }
  if (trimmed.includes('!=')) {
    const [lhs = '', rhs = ''] = trimmed.split('!=').map((s) => s.trim());
    const val = resolveBinding(state, lhs);
    return String(val) !== rhs.replace(/^['"]|['"]$/g, '');
  }
  return Boolean(resolveBinding(state, trimmed));
}

export function collectUISnapshotHeadless(
  screen: UIScreenSpec | null,
  state: Record<string, unknown>,
): UIRectSnapshot[] {
  if (!screen) return [];
  const out: UIRectSnapshot[] = [];
  const walk = (node: UINodeSpec, parentVisible: boolean, idx: number): void => {
    const visible = parentVisible && evaluateVisibleWhen(state, node.visibleWhen);
    const bound = resolveBinding(state, node.bind);
    const text =
      node.text !== undefined && bound !== undefined
        ? node.text.replace('{value}', String(bound))
        : node.text ?? (bound !== undefined ? String(bound) : undefined);
    out.push({
      id: node.id,
      kind: node.kind,
      text,
      visible,
      enabled: visible,
      rect: [16, 16 + idx * 36, 180, 32],
    });
    for (let i = 0; i < (node.children?.length ?? 0); i++) {
      walk(node.children![i]!, visible, idx + i + 1);
    }
  };
  walk(screen.root, true, 0);
  return out;
}

export class DeclarativeUIRenderer {
  private layer: HTMLDivElement | null = null;
  private screen: UIScreenSpec | null = null;
  private elements = new Map<
    string,
    { el: HTMLElement; spec: UINodeSpec; defaultDisplay: string; barFill?: HTMLDivElement }
  >();

  mount(container: HTMLElement, screen: UIScreenSpec, world: World): void {
    this.unmount();
    this.screen = screen;

    const layer = document.createElement('div');
    layer.dataset['smitharnessUi'] = screen.id;
    Object.assign(layer.style, {
      position: 'absolute',
      inset: '0',
      pointerEvents: 'none',
      fontFamily: screen.theme.fontFamily,
      color: screen.theme.textColor,
      userSelect: 'none',
      zIndex: '10',
    });

    const rootEl = this.buildNode(screen.root, screen, world);
    layer.appendChild(rootEl);
    container.style.position = container.style.position || 'relative';
    container.appendChild(layer);
    this.layer = layer;
    this.sync(world);
  }

  private buildNode(spec: UINodeSpec, screen: UIScreenSpec, world: World): HTMLElement {
    let el: HTMLElement;
    let barFill: HTMLDivElement | undefined;

    if (spec.kind === 'button') {
      const btn = document.createElement('button');
      btn.type = 'button';
      Object.assign(btn.style, {
        pointerEvents: 'auto',
        cursor: 'pointer',
        padding: '8px 16px',
        borderRadius: '8px',
        border: `1px solid ${screen.theme.accentColor}`,
        background: screen.theme.accentColor,
        color: '#0f172a',
        fontWeight: '700',
        fontSize: '14px',
      });
      btn.addEventListener('click', () => {
        if (spec.action) {
          world.input.triggerAction(spec.action);
        }
      });
      el = btn;
    } else if (spec.kind === 'bar') {
      const track = document.createElement('div');
      Object.assign(track.style, {
        width: '160px',
        height: '12px',
        background: 'rgba(148, 163, 184, 0.25)',
        borderRadius: '999px',
        overflow: 'hidden',
      });
      barFill = document.createElement('div');
      Object.assign(barFill.style, {
        height: '100%',
        width: '100%',
        background: screen.theme.accentColor,
        transition: 'width 80ms linear',
      });
      track.appendChild(barFill);
      el = track;
    } else {
      const div = document.createElement('div');
      if (spec.kind === 'panel') {
        Object.assign(div.style, {
          background: screen.theme.panelBg,
          padding: '12px 16px',
          borderRadius: '10px',
          backdropFilter: 'blur(6px)',
          border: '1px solid rgba(148, 163, 184, 0.25)',
        });
      } else if (spec.kind === 'row') {
        Object.assign(div.style, { display: 'flex', flexDirection: 'row', gap: '10px', alignItems: 'center' });
      } else if (spec.kind === 'column') {
        Object.assign(div.style, { display: 'flex', flexDirection: 'column', gap: '8px' });
      } else if (spec.kind === 'spacer') {
        div.style.flex = '1';
      }
      el = div;
    }

    el.setAttribute('data-ui-id', spec.id);
    if (spec.style) {
      for (const [k, v] of Object.entries(spec.style)) {
        (el.style as unknown as Record<string, string>)[k] =
          typeof v === 'number' ? (UNITLESS_CSS_PROPS.has(k) ? String(v) : `${v}px`) : v;
      }
    }
    const defaultDisplay = el.style.display;

    if (spec.children) {
      for (const child of spec.children) {
        el.appendChild(this.buildNode(child, screen, world));
      }
    }

    this.elements.set(spec.id, { el, spec, defaultDisplay, barFill });
    return el;
  }

  sync(world: World): void {
    const state = world.gameState;
    for (const { el, spec, defaultDisplay, barFill } of this.elements.values()) {
      const vis = evaluateVisibleWhen(state, spec.visibleWhen);
      el.style.display = vis ? defaultDisplay : 'none';
      const bound = resolveBinding(state, spec.bind);
      if (spec.kind === 'bar' && barFill) {
        const cur = Number(bound ?? 0);
        const max = Number(resolveBinding(state, spec.maxBind) ?? spec.maxValue ?? 100);
        const pct = max > 0 ? Math.max(0, Math.min(100, (cur / max) * 100)) : 0;
        barFill.style.width = `${pct}%`;
      } else if (spec.kind === 'label' || spec.kind === 'button') {
        const text =
          spec.text !== undefined && bound !== undefined
            ? spec.text.replace('{value}', String(bound))
            : spec.text ?? (bound !== undefined ? String(bound) : '');
        if (el.children.length === 0 && el.textContent !== text) {
          el.textContent = text;
        }
      }
    }
  }

  private isElementVisible(el: HTMLElement): boolean {
    let cur: HTMLElement | null = el;
    while (cur && cur !== this.layer) {
      if (cur.style.display === 'none') return false;
      cur = cur.parentElement;
    }
    return true;
  }

  clickById(uiId: string): boolean {
    const entry = this.elements.get(uiId);
    if (!entry || !this.isElementVisible(entry.el)) return false;
    entry.el.click();
    return true;
  }

  getSnapshot(world: World): UIRectSnapshot[] {
    if (!this.layer) {
      return collectUISnapshotHeadless(this.screen, world.gameState);
    }
    const out: UIRectSnapshot[] = [];
    for (const { el, spec } of this.elements.values()) {
      const r = el.getBoundingClientRect();
      const visible = el.style.display !== 'none' && r.width > 0 && r.height > 0;
      out.push({
        id: spec.id,
        kind: spec.kind,
        text: el.textContent ?? undefined,
        visible,
        enabled: visible && !(el instanceof HTMLButtonElement && el.disabled),
        rect: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)],
      });
    }
    return out;
  }

  unmount(): void {
    this.layer?.remove();
    this.layer = null;
    this.elements.clear();
    this.screen = null;
  }
}
