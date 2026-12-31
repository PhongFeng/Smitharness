import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import * as SkeletonUtils from 'three/examples/jsm/utils/SkeletonUtils.js';
import type { AssetManifest, EntitySpec, Vec3, VisualComponent } from '../schema/index.js';
import type { EntityRecord, World } from '../core/world.js';
import { degToRad } from '../core/transform.js';
import type { DebugOverlayMode, RenderStats, SceneRenderer } from './types.js';

interface EntityRenderNode {
  object: THREE.Object3D;
  ownsResources: boolean;
  mixer?: THREE.AnimationMixer;
  clips?: Map<string, THREE.AnimationAction>;
  activeClip?: string;
  atlasTimer?: number;
  atlasClip?: string;
  atlasTexture?: THREE.Texture;
  debugMesh?: THREE.LineSegments;
}

function parseColorHex(hex: string): { color: THREE.Color; opacity: number; transparent: boolean } {
  const m8 = /^#([0-9a-fA-F]{6})([0-9a-fA-F]{2})$/.exec(hex.trim());
  if (m8) {
    const opacity = parseInt(m8[2]!, 16) / 255;
    return { color: new THREE.Color(`#${m8[1]!}`), opacity, transparent: opacity < 1 };
  }
  return { color: new THREE.Color(hex), opacity: 1, transparent: false };
}

export class ThreeRenderer implements SceneRenderer {
  private renderer: THREE.WebGLRenderer | null = null;
  private scene = new THREE.Scene();
  private camera: THREE.PerspectiveCamera | THREE.OrthographicCamera | null = null;
  private nodes = new Map<string, EntityRenderNode>();
  private debugGroup = new THREE.Group();
  private debugMode: DebugOverlayMode = 'none';
  private assets: AssetManifest = { schemaVersion: 1, models: {}, sprites: {}, atlases: {}, audio: {} };
  private textureLoader = new THREE.TextureLoader();
  private gltfLoader = new GLTFLoader();
  private textureCache = new Map<string, THREE.Texture>();
  private gltfCache = new Map<string, Promise<THREE.Group>>();
  private gltfResolved = new Map<string, THREE.Group>();
  private disposed = false;
  private width = 1280;
  private height = 720;
  private lastFrameMs = 0;
  private fps = 60;
  private resizeObserver: ResizeObserver | null = null;

  async init(container: HTMLElement | null, world: World, assets: AssetManifest): Promise<void> {
    this.assets = assets;
    this.width = container?.clientWidth || world.config.resolution.width;
    this.height = container?.clientHeight || world.config.resolution.height;

    const renderer = new THREE.WebGLRenderer({ antialias: !world.config.pixelArt, powerPreference: 'high-performance' });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(this.width, this.height, false);
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = world.space === '2d' ? THREE.NoToneMapping : THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.05;
    if (world.space !== '2d') {
      renderer.shadowMap.enabled = true;
      renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    }

    renderer.domElement.style.width = '100%';
    renderer.domElement.style.height = '100%';
    renderer.domElement.style.display = 'block';
    if (container) {
      container.innerHTML = '';
      container.appendChild(renderer.domElement);
      if (typeof ResizeObserver !== 'undefined') {
        this.resizeObserver = new ResizeObserver(() => {
          const w = container.clientWidth || world.config.resolution.width;
          const h = container.clientHeight || world.config.resolution.height;
          this.handleResize(w, h, world);
        });
        this.resizeObserver.observe(container);
      }
    }
    this.renderer = renderer;

    const env = world.spec.environment;
    this.scene.background = new THREE.Color(env.backgroundColor);
    if (env.fogColor && env.fogNear && env.fogFar) {
      this.scene.fog = new THREE.Fog(env.fogColor, env.fogNear, env.fogFar);
    }

    if (world.space !== '2d') {
      const hemi = new THREE.HemisphereLight(env.ambientColor, '#1e293b', env.ambientIntensity);
      this.scene.add(hemi);
      const sun = new THREE.DirectionalLight(env.sunColor, env.sunIntensity);
      sun.position.set(env.sunDirection[0], env.sunDirection[1], env.sunDirection[2]);
      sun.castShadow = true;
      sun.shadow.mapSize.set(1024, 1024);
      sun.shadow.camera.near = 0.5;
      sun.shadow.camera.far = 80;
      const d = 22;
      sun.shadow.camera.left = -d;
      sun.shadow.camera.right = d;
      sun.shadow.camera.top = d;
      sun.shadow.camera.bottom = -d;
      this.scene.add(sun);
    } else {
      const ambient = new THREE.AmbientLight('#ffffff', 1.0);
      this.scene.add(ambient);
    }

    this.debugGroup.visible = false;
    this.debugGroup.renderOrder = 999;
    this.scene.add(this.debugGroup);

    this.setupCamera(world);
    this.syncWorld(world, 0);
  }

  private setupCamera(world: World): void {
    const camCfg = world.spec.camera;
    const mode = camCfg.mode ?? (world.space === '2d' ? 'orthographic' : 'perspective');
    const aspect = this.width / Math.max(this.height, 1);

    if (mode === 'orthographic') {
      const halfH = camCfg.orthoSize * 0.5;
      const halfW = halfH * aspect;
      const cam = new THREE.OrthographicCamera(-halfW, halfW, halfH, -halfH, -200, 200);
      cam.position.set(camCfg.position[0], camCfg.position[1], world.space === '2d' ? 20 : camCfg.position[2]);
      cam.lookAt(camCfg.lookAt[0], camCfg.lookAt[1], camCfg.lookAt[2]);
      this.camera = cam;
    } else {
      const cam = new THREE.PerspectiveCamera(camCfg.fov, aspect, 0.1, 300);
      cam.position.set(camCfg.position[0], camCfg.position[1], camCfg.position[2]);
      cam.lookAt(camCfg.lookAt[0], camCfg.lookAt[1], camCfg.lookAt[2]);
      this.camera = cam;
    }
  }

  private handleResize(w: number, h: number, world: World): void {
    this.width = w;
    this.height = h;
    this.renderer?.setSize(w, h, false);
    if (!this.camera) return;
    const aspect = w / Math.max(h, 1);
    if (this.camera instanceof THREE.PerspectiveCamera) {
      this.camera.aspect = aspect;
      this.camera.updateProjectionMatrix();
    } else {
      const halfH = world.spec.camera.orthoSize * 0.5;
      const halfW = halfH * aspect;
      this.camera.left = -halfW;
      this.camera.right = halfW;
      this.camera.top = halfH;
      this.camera.bottom = -halfH;
      this.camera.updateProjectionMatrix();
    }
  }

  syncWorld(world: World, dtSec: number): void {
    const aliveIds = new Set<string>();
    for (const entity of world.allEntities()) {
      aliveIds.add(entity.id);
      let node = this.nodes.get(entity.id);
      if (!node && (entity.visual || entity.physics)) {
        node = this.createEntityNode(entity, world);
        this.nodes.set(entity.id, node);
        this.scene.add(node.object);
        if (node.debugMesh) {
          this.debugGroup.add(node.debugMesh);
        }
      }
      if (!node) continue;

      node.object.visible = entity.visible;
      const tr = entity.transform;
      node.object.position.set(tr.position[0], tr.position[1], tr.position[2]);
      node.object.rotation.set(
        degToRad(tr.rotationDeg[0]),
        degToRad(tr.rotationDeg[1]),
        degToRad(tr.rotationDeg[2]),
      );
      node.object.scale.set(tr.scale[0], tr.scale[1], tr.scale[2]);
      node.object.renderOrder = tr.layer * 1000 + tr.zOrder;

      // 2.5D billboard sprites face the active camera
      if (
        this.camera &&
        (entity.visual?.kind === 'sprite' || entity.visual?.kind === 'spriteAnimator') &&
        entity.visual.billboard
      ) {
        node.object.quaternion.copy(this.camera.quaternion);
      }

      if (entity.visual?.kind === 'mesh' && node.clips && entity.visual.clip && entity.visual.clip !== node.activeClip) {
        const nextAction = node.clips.get(entity.visual.clip);
        if (nextAction) {
          const prevAction = node.activeClip ? node.clips.get(node.activeClip) : undefined;
          prevAction?.fadeOut(0.15);
          nextAction.reset();
          nextAction.setLoop(entity.visual.loop ? THREE.LoopRepeat : THREE.LoopOnce, Infinity);
          nextAction.fadeIn(0.15).play();
          node.activeClip = entity.visual.clip;
        }
      }

      if (node.mixer && dtSec > 0) {
        node.mixer.update(dtSec);
      }

      if (entity.visual?.kind === 'spriteAnimator' && node.atlasTexture) {
        this.updateSpriteAtlasFrame(entity.visual, node, dtSec);
      }

      if (node.debugMesh && entity.physics) {
        const off = entity.physics.offset;
        node.debugMesh.position.set(
          tr.position[0] + off[0],
          tr.position[1] + off[1],
          tr.position[2] + off[2],
        );
        node.debugMesh.rotation.copy(node.object.rotation);
      }
    }

    for (const [id, node] of this.nodes.entries()) {
      if (!aliveIds.has(id)) {
        this.scene.remove(node.object);
        if (node.debugMesh) {
          this.debugGroup.remove(node.debugMesh);
          this.disposeObject(node.debugMesh);
        }
        node.mixer?.stopAllAction();
        node.atlasTexture?.dispose();
        if (node.ownsResources) {
          this.disposeObject(node.object);
        }
        this.nodes.delete(id);
      }
    }

    // Camera follow target if configured
    const camCfg = world.spec.camera;
    if (this.camera && camCfg.followEntityId) {
      const target = world.getEntity(camCfg.followEntityId);
      if (target) {
        const off = camCfg.followOffset ?? (world.space === '2d' ? [0, 0, 20] : [0, 6, 10]);
        const p = target.transform.position;
        this.camera.position.set(p[0] + off[0], p[1] + off[1], p[2] + off[2]);
        this.camera.lookAt(p[0], p[1], p[2]);
      }
    }
  }

  private createEntityNode(entity: EntityRecord, world: World): EntityRenderNode {
    const visual = entity.visual;
    const root = new THREE.Group();
    root.name = entity.id;
    const node: EntityRenderNode = { object: root, ownsResources: true };

    if (visual) {
      switch (visual.kind) {
        case 'primitive3d': {
          const geom = this.makePrimitiveGeometry(visual);
          const col = parseColorHex(visual.color);
          const mat = new THREE.MeshStandardMaterial({
            color: col.color,
            opacity: col.opacity,
            transparent: col.transparent,
            roughness: visual.roughness,
            metalness: visual.metalness,
          });
          const mesh = new THREE.Mesh(geom, mat);
          mesh.castShadow = visual.castShadow;
          mesh.receiveShadow = visual.receiveShadow;
          if (visual.shape === 'plane') {
            mesh.rotation.x = -Math.PI / 2;
          }
          root.add(mesh);
          break;
        }
        case 'shape2d': {
          const geom =
            visual.shape === 'circle'
              ? new THREE.CircleGeometry(Math.max(visual.size[0], visual.size[1]) * 0.5, 24)
              : new THREE.PlaneGeometry(visual.size[0], visual.size[1]);
          const col = parseColorHex(visual.color);
          const mat = new THREE.MeshBasicMaterial({
            color: col.color,
            opacity: col.opacity,
            transparent: col.transparent,
            side: THREE.DoubleSide,
          });
          root.add(new THREE.Mesh(geom, mat));
          break;
        }
        case 'sprite': {
          const spec = this.assets.sprites[visual.spriteId];
          const tex = spec ? this.loadTexture(spec.path, spec.pixelArt || world.config.pixelArt) : null;
          const col = parseColorHex(visual.color);
          const geom = new THREE.PlaneGeometry(visual.size[0], visual.size[1]);
          const mat = new THREE.MeshBasicMaterial({
            map: tex,
            color: col.color,
            opacity: col.opacity,
            transparent: true,
            side: THREE.DoubleSide,
          });
          const mesh = new THREE.Mesh(geom, mat);
          if (visual.flipX) mesh.scale.x = -1;
          if (visual.flipY) mesh.scale.y = -1;
          root.add(mesh);
          break;
        }
        case 'spriteAnimator': {
          const atlas = this.assets.atlases[visual.atlasId];
          const tex = atlas ? this.loadTexture(atlas.path, atlas.pixelArt || world.config.pixelArt).clone() : null;
          if (tex && atlas) {
            tex.needsUpdate = true;
            tex.repeat.set(1 / atlas.columns, 1 / atlas.rows);
            node.atlasTexture = tex;
            node.atlasTimer = 0;
            node.atlasClip = visual.clip;
          }
          const col = parseColorHex(visual.color);
          const geom = new THREE.PlaneGeometry(visual.size[0], visual.size[1]);
          const mat = new THREE.MeshBasicMaterial({
            map: tex,
            color: col.color,
            opacity: col.opacity,
            transparent: true,
            side: THREE.DoubleSide,
          });
          const mesh = new THREE.Mesh(geom, mat);
          if (visual.flipX) mesh.scale.x = -1;
          root.add(mesh);
          break;
        }
        case 'tilemap': {
          const half = visual.tileSize * 0.5;
          const tileGeom = new THREE.PlaneGeometry(visual.tileSize, visual.tileSize);
          const matCache = new Map<string, THREE.MeshBasicMaterial>();
          for (let r = 0; r < visual.height; r++) {
            for (let c = 0; c < visual.width; c++) {
              const tileVal = visual.tiles[r * visual.width + c] ?? 0;
              if (tileVal === 0) continue;
              const hex = visual.palette[String(tileVal)] ?? '#475569';
              let mat = matCache.get(hex);
              if (!mat) {
                const col = parseColorHex(hex);
                mat = new THREE.MeshBasicMaterial({
                  color: col.color,
                  opacity: col.opacity,
                  transparent: col.transparent,
                  side: THREE.DoubleSide,
                });
                matCache.set(hex, mat);
              }
              const tile = new THREE.Mesh(tileGeom, mat);
              tile.position.set(c * visual.tileSize + half, -r * visual.tileSize - half, 0);
              root.add(tile);
            }
          }
          break;
        }
        case 'mesh': {
          node.ownsResources = false;
          const modelSpec = this.assets.models[visual.modelId];
          if (modelSpec) {
            void this.attachGlbModel(entity.id, modelSpec.path, visual, root, node);
          }
          break;
        }
      }
    }

    if (entity.physics) {
      node.debugMesh = this.buildDebugColliderMesh(entity.physics);
    }

    return node;
  }

  private async attachGlbModel(
    entityId: string,
    path: string,
    visual: Extract<VisualComponent, { kind: 'mesh' }>,
    root: THREE.Group,
    node: EntityRenderNode,
  ): Promise<void> {
    let promise = this.gltfCache.get(path);
    if (!promise) {
      promise = new Promise<THREE.Group>((resolve, reject) => {
        this.gltfLoader.load(
          path,
          (gltf) => {
            gltf.scene.userData['__animations'] = gltf.animations;
            this.gltfResolved.set(path, gltf.scene);
            resolve(gltf.scene);
          },
          undefined,
          reject,
        );
      });
      this.gltfCache.set(path, promise);
    }
    try {
      const template = await promise;
      if (this.disposed || this.nodes.get(entityId) !== node) {
        return;
      }
      const cloned = SkeletonUtils.clone(template);
      cloned.traverse((obj) => {
        if (obj instanceof THREE.Mesh) {
          obj.castShadow = visual.castShadow;
          obj.receiveShadow = visual.receiveShadow;
        }
      });
      root.add(cloned);
      const animations = (template.userData['__animations'] as THREE.AnimationClip[] | undefined) ?? [];
      if (animations.length > 0) {
        const mixer = new THREE.AnimationMixer(cloned);
        const clips = new Map<string, THREE.AnimationAction>();
        for (const clip of animations) {
          clips.set(clip.name, mixer.clipAction(clip));
        }
        node.mixer = mixer;
        node.clips = clips;
        const chosen = visual.clip ? clips.get(visual.clip) : clips.values().next().value;
        if (chosen) {
          chosen.setLoop(visual.loop ? THREE.LoopRepeat : THREE.LoopOnce, Infinity);
          chosen.play();
          node.activeClip = visual.clip ?? animations[0]?.name;
        }
      }
    } catch {
      if (this.disposed || this.nodes.get(entityId) !== node) {
        return;
      }
      // Fallback wireframe box if asset URL fails to load in browser
      const fallback = new THREE.Mesh(
        new THREE.BoxGeometry(1, 1, 1),
        new THREE.MeshStandardMaterial({ color: '#f43f5e', wireframe: true }),
      );
      node.ownsResources = true;
      root.add(fallback);
    }
  }

  private updateSpriteAtlasFrame(
    visual: Extract<VisualComponent, { kind: 'spriteAnimator' }>,
    node: EntityRenderNode,
    dtSec: number,
  ): void {
    const atlas = this.assets.atlases[visual.atlasId];
    const clip = atlas?.clips[visual.clip];
    if (!atlas || !clip || !node.atlasTexture) return;
    if (node.atlasClip !== visual.clip) {
      node.atlasClip = visual.clip;
      node.atlasTimer = 0;
    }
    node.atlasTimer = (node.atlasTimer ?? 0) + dtSec;
    const rawIndex = Math.floor(node.atlasTimer * clip.fps);
    const frameIndex = clip.loop
      ? clip.frames[rawIndex % clip.frames.length] ?? 0
      : clip.frames[Math.min(rawIndex, clip.frames.length - 1)] ?? 0;
    const col = frameIndex % atlas.columns;
    const row = Math.floor(frameIndex / atlas.columns);
    node.atlasTexture.offset.set(col / atlas.columns, 1 - (row + 1) / atlas.rows);
  }

  private makePrimitiveGeometry(visual: Extract<VisualComponent, { kind: 'primitive3d' }>): THREE.BufferGeometry {
    const [sx, sy, sz] = visual.size;
    switch (visual.shape) {
      case 'box':
        return new THREE.BoxGeometry(sx, sy, sz);
      case 'sphere':
        return new THREE.SphereGeometry(sx * 0.5, 24, 16);
      case 'capsule':
        return new THREE.CapsuleGeometry(sx * 0.5, Math.max(0.01, sy - sx), 8, 16);
      case 'cylinder':
        return new THREE.CylinderGeometry(sx * 0.5, sz * 0.5, sy, 20);
      case 'plane':
        return new THREE.PlaneGeometry(sx, sz);
    }
  }

  private buildDebugColliderMesh(phys: NonNullable<EntitySpec['physics']>): THREE.LineSegments {
    const c = phys.collider;
    let geom: THREE.BufferGeometry;
    switch (c.shape) {
      case 'box':
        geom = new THREE.BoxGeometry(c.halfExtents[0] * 2, c.halfExtents[1] * 2, c.halfExtents[2] * 2);
        break;
      case 'box2d':
        geom = new THREE.BoxGeometry(c.halfExtents[0] * 2, c.halfExtents[1] * 2, 0.15);
        break;
      case 'sphere':
      case 'circle2d':
        geom = new THREE.SphereGeometry(c.radius, 12, 8);
        break;
      case 'capsule':
        geom = new THREE.CapsuleGeometry(c.radius, c.halfHeight * 2, 6, 12);
        break;
    }
    const edges = new THREE.EdgesGeometry(geom);
    geom.dispose();
    const color = phys.sensor ? '#facc15' : phys.bodyType === 'dynamic' ? '#22d3ee' : '#4ade80';
    return new THREE.LineSegments(
      edges,
      new THREE.LineBasicMaterial({ color, depthTest: false, transparent: true, opacity: 0.92 }),
    );
  }

  private loadTexture(path: string, pixelArt: boolean): THREE.Texture {
    const key = `${path}::${pixelArt ? 'px' : 'lin'}`;
    const existing = this.textureCache.get(key);
    if (existing) return existing;
    const tex = this.textureLoader.load(path);
    tex.colorSpace = THREE.SRGBColorSpace;
    if (pixelArt) {
      tex.magFilter = THREE.NearestFilter;
      tex.minFilter = THREE.NearestFilter;
      tex.generateMipmaps = false;
    }
    this.textureCache.set(key, tex);
    return tex;
  }

  render(_world: World): void {
    if (!this.renderer || !this.camera) return;
    const now = performance.now();
    if (this.lastFrameMs > 0) {
      const dt = now - this.lastFrameMs;
      if (dt > 0) this.fps = this.fps * 0.9 + (1000 / dt) * 0.1;
    }
    this.lastFrameMs = now;
    this.renderer.render(this.scene, this.camera);
  }

  setDebugMode(mode: DebugOverlayMode): void {
    this.debugMode = mode;
    this.debugGroup.visible = mode === 'colliders' || mode === 'bounds';
    const wireframe = mode === 'wireframe';
    for (const node of this.nodes.values()) {
      node.object.traverse((obj) => {
        if (obj instanceof THREE.Mesh && obj.material && 'wireframe' in obj.material) {
          (obj.material as THREE.MeshStandardMaterial).wireframe = wireframe;
        }
      });
    }
  }

  getDebugMode(): DebugOverlayMode {
    return this.debugMode;
  }

  projectEntityBBox(entity: EntityRecord): [number, number, number, number] | undefined {
    const node = this.nodes.get(entity.id);
    if (!node || !this.camera) return undefined;
    const box = new THREE.Box3().setFromObject(node.object);
    if (box.isEmpty()) return undefined;

    const corners = [
      new THREE.Vector3(box.min.x, box.min.y, box.min.z),
      new THREE.Vector3(box.min.x, box.min.y, box.max.z),
      new THREE.Vector3(box.min.x, box.max.y, box.min.z),
      new THREE.Vector3(box.min.x, box.max.y, box.max.z),
      new THREE.Vector3(box.max.x, box.min.y, box.min.z),
      new THREE.Vector3(box.max.x, box.min.y, box.max.z),
      new THREE.Vector3(box.max.x, box.max.y, box.min.z),
      new THREE.Vector3(box.max.x, box.max.y, box.max.z),
    ];
    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    let visibleCorners = 0;
    for (const c of corners) {
      c.project(this.camera);
      if (c.z < -1 || c.z > 1) continue;
      visibleCorners += 1;
      const sx = (c.x * 0.5 + 0.5) * this.width;
      const sy = (-c.y * 0.5 + 0.5) * this.height;
      minX = Math.min(minX, sx);
      minY = Math.min(minY, sy);
      maxX = Math.max(maxX, sx);
      maxY = Math.max(maxY, sy);
    }
    if (visibleCorners === 0 || !Number.isFinite(minX)) return undefined;
    return [
      Math.round(minX),
      Math.round(minY),
      Math.max(1, Math.round(maxX - minX)),
      Math.max(1, Math.round(maxY - minY)),
    ];
  }

  projectPoint(point: Vec3): [number, number] | undefined {
    if (!this.camera) return undefined;
    const v = new THREE.Vector3(point[0], point[1], point[2]).project(this.camera);
    return [
      Math.round((v.x * 0.5 + 0.5) * this.width),
      Math.round((-v.y * 0.5 + 0.5) * this.height),
    ];
  }

  getStats(): RenderStats {
    const info = this.renderer?.info.render;
    return {
      fps: Math.round(this.fps * 10) / 10,
      drawCalls: info?.calls ?? 0,
      triangles: info?.triangles ?? 0,
    };
  }

  private disposeObject(obj: THREE.Object3D): void {
    obj.traverse((child) => {
      if (child instanceof THREE.Mesh || child instanceof THREE.LineSegments) {
        child.geometry?.dispose();
        if (Array.isArray(child.material)) {
          for (const m of child.material) m.dispose();
        } else {
          child.material?.dispose();
        }
      }
    });
  }

  dispose(): void {
    this.disposed = true;
    this.resizeObserver?.disconnect();
    for (const node of this.nodes.values()) {
      node.mixer?.stopAllAction();
      node.atlasTexture?.dispose();
      if (node.ownsResources) {
        this.disposeObject(node.object);
      }
      if (node.debugMesh) this.disposeObject(node.debugMesh);
    }
    this.nodes.clear();
    for (const tpl of this.gltfResolved.values()) {
      this.disposeObject(tpl);
    }
    this.gltfResolved.clear();
    this.gltfCache.clear();
    for (const tex of this.textureCache.values()) {
      tex.dispose();
    }
    this.textureCache.clear();
    this.renderer?.dispose();
    this.renderer = null;
  }
}
