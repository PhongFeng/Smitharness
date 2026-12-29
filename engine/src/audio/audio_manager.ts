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
  private buffers = new Map<string, AudioBuffer>();
  private activeSources = new Map<string, AudioBufferSourceNode>();
  private busVolumes: Record<AudioBusName, number> = { bgm: 0.7, sfx: 1.0, ui: 0.85 };

  constructor(private readonly assets: AssetManifest) {}

  private ensureContext(): AudioContext | null {
    if (typeof window === 'undefined' || typeof AudioContext === 'undefined') return null;
    if (!this.ctx) {
      this.ctx = new AudioContext();
    }
    if (this.ctx.state === 'suspended') {
      void this.ctx.resume();
    }
    return this.ctx;
  }

  play(audioId: string): void {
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
    if (loop) {
      this.stop(audioId);
    }
    const source = ctx.createBufferSource();
    source.buffer = buffer;
    source.loop = loop;
    const gain = ctx.createGain();
    gain.gain.value = volume * this.busVolumes[bus];
    source.connect(gain);
    gain.connect(ctx.destination);
    source.onended = () => {
      if (this.activeSources.get(audioId) === source) {
        this.activeSources.delete(audioId);
      }
    };
    this.activeSources.set(audioId, source);
    source.start(0);
  }

  stop(audioId: string): void {
    const src = this.activeSources.get(audioId);
    if (src) {
      try {
        src.stop();
      } catch {
        // Already stopped
      }
      this.activeSources.delete(audioId);
    }
  }

  setBusVolume(bus: AudioBusName, volume: number): void {
    this.busVolumes[bus] = Math.max(0, Math.min(2, volume));
  }

  activeChannels(): string[] {
    return Array.from(this.activeSources.keys());
  }

  dispose(): void {
    for (const id of Array.from(this.activeSources.keys())) {
      this.stop(id);
    }
    void this.ctx?.close();
    this.ctx = null;
    this.buffers.clear();
  }
}
