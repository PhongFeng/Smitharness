export interface EngineEvent {
  type: string;
  payload?: Record<string, unknown>;
  tick: number;
}

export type EventListener = (event: EngineEvent) => void;

export class EventBus {
  private listeners = new Map<string, Set<EventListener>>();
  private queue: EngineEvent[] = [];

  on(type: string, listener: EventListener): () => void {
    let bucket = this.listeners.get(type);
    if (!bucket) {
      bucket = new Set();
      this.listeners.set(type, bucket);
    }
    bucket.add(listener);
    return () => {
      bucket?.delete(listener);
    };
  }

  emit(type: string, payload: Record<string, unknown> | undefined, tick: number): void {
    const ev: EngineEvent = { type, payload, tick };
    this.queue.push(ev);
    const exact = this.listeners.get(type);
    if (exact) {
      for (const fn of exact) fn(ev);
    }
    const wildcard = this.listeners.get('*');
    if (wildcard) {
      for (const fn of wildcard) fn(ev);
    }
  }

  drain(): EngineEvent[] {
    const out = this.queue;
    this.queue = [];
    return out;
  }

  clear(): void {
    this.queue = [];
    this.listeners.clear();
  }
}
