import type { AssetManifest } from '../schema/index.js';

export type AudioBusName = 'bgm' | 'sfx' | 'ui';

export interface AudioBackend {
  play(audioId: string): void;
  stop(audioId: string): void;
  setBusVolume(bus: AudioBusName, volume: number): void;
  activeChannels(): string[];
  dispose(): void;
}

export class NullAudioManager implements AudioBackend {
  private active = new Set<string>();
  private busVolumes: Record<AudioBusName, number> = { bgm: 0.7, sfx: 1.0, ui: 0.85 };

  play(audioId: string): void {
    this.active.add(audioId);
  }

  stop(audioId: string): void {
    this.active.delete(audioId);
  }

  setBusVolume(bus: AudioBusName, volume: number): void {
    this.busVolumes[bus] = Math.max(0, Math.min(2, volume));
  }

  activeChannels(): string[] {
    return Array.from(this.active);
  }

  dispose(): void {
    this.active.clear();
  }
}

export class WebAudioManager implements AudioBackend {
  private ctx: AudioContext | null = null;
  private busGains: Partial<Record<AudioBusName, GainNode>> = {};
  private buffers = new Map<string, AudioBuffer>();
  private activeSources = new Map<string, Set<AudioBufferSourceNode>>();
  private busVolumes: Record<AudioBusName, number> = { bgm: 0.7, sfx: 1.0, ui: 0.85 };
  private disposed = false;

  constructor(private readonly assets: AssetManifest) {}

  private ensureContext(): AudioContext | null {
    if (this.disposed || typeof window === 'undefined' || typeof AudioContext === 'undefined') return null;
    if (!this.ctx) {
      this.ctx = new AudioContext();
      for (const bus of ['bgm', 'sfx', 'ui'] as const) {
        const g = this.ctx.createGain();
        g.gain.value = this.busVolumes[bus];
        g.connect(this.ctx.destination);
        this.busGains[bus] = g;
      }
    }
    if (this.ctx.state === 'suspended') {
      void this.ctx.resume();
    }
    return this.ctx;
  }

  play(audioId: string): void {
    if (this.disposed) return;
    const spec = this.assets.audio[audioId];
    if (!spec) return;
    const ctx = this.ensureContext();
    if (!ctx) return;

    const existing = this.buffers.get(audioId);
    if (existing) {
      this.startBuffer(ctx, audioId, existing, spec.bus, spec.loop, spec.volume);
      return;
    }

    void fetch(spec.path)
      .then((r) => r.arrayBuffer())
      .then((buf) => ctx.decodeAudioData(buf))
      .then((decoded) => {
        if (this.disposed || this.ctx !== ctx) return;
        this.buffers.set(audioId, decoded);
        this.startBuffer(ctx, audioId, decoded, spec.bus, spec.loop, spec.volume);
      })
      .catch(() => {
        // Ignore blocked autoplay or missing clip in sandboxed environments
      });
  }

  private startBuffer(
    ctx: AudioContext,
    audioId: string,
    buffer: AudioBuffer,
    bus: AudioBusName,
    loop: boolean,
    volume: number,
  ): void {
    if (this.disposed) return;
    if (loop) {
      this.stop(audioId);
    }
    const source = ctx.createBufferSource();
    source.buffer = buffer;
    source.loop = loop;
    const gain = ctx.createGain();
    gain.gain.value = volume;
    source.connect(gain);
    gain.connect(this.busGains[bus] ?? ctx.destination);
    let set = this.activeSources.get(audioId);
    if (!set) {
      set = new Set();
      this.activeSources.set(audioId, set);
    }
    set.add(source);
    source.onended = () => {
      const cur = this.activeSources.get(audioId);
      if (cur) {
        cur.delete(source);
        if (cur.size === 0) this.activeSources.delete(audioId);
      }
    };
    source.start(0);
  }

  stop(audioId: string): void {
    const set = this.activeSources.get(audioId);
    if (!set) return;
    for (const src of Array.from(set)) {
      try {
        src.stop();
      } catch {
        // Already stopped
      }
    }
    this.activeSources.delete(audioId);
  }

  setBusVolume(bus: AudioBusName, volume: number): void {
    const clamped = Math.max(0, Math.min(2, volume));
    this.busVolumes[bus] = clamped;
    const gainNode = this.busGains[bus];
    if (gainNode) {
      gainNode.gain.value = clamped;
    }
  }

  activeChannels(): string[] {
    return Array.from(this.activeSources.keys());
  }

  dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    for (const id of Array.from(this.activeSources.keys())) {
      this.stop(id);
    }
    void this.ctx?.close();
    this.ctx = null;
    this.busGains = {};
    this.buffers.clear();
  }
}
