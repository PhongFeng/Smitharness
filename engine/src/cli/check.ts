import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import {
  AssetManifestSchema,
  EngineConfigSchema,
  PrefabSchema,
  QAScriptSchema,
  UIScreenSchema,
  WorldSchema,
  type AssetManifest,
  type PrefabSpec,
  type UINodeSpec,
  type UIScreenSpec,
  type WorldSpec,
} from '../schema/index.js';

export interface CheckIssue {
  code: string;
  file: string;
  message: string;
  hint?: string;
}

export interface ProjectCheckResult {
  passed: boolean;
  engine: 'smitharness';
  space: string;
  checkedFiles: number;
  typecheckOk: boolean;
  issues: CheckIssue[];
}

function readJsonFile(filePath: string): { ok: true; data: unknown } | { ok: false; error: string } {
  try {
    const raw = fs.readFileSync(filePath, 'utf-8');
    return { ok: true, data: JSON.parse(raw) };
  } catch (err) {
    return { ok: false, error: err instanceof Error ? err.message : String(err) };
  }
}

function sha256File(filePath: string): string {
  return crypto.createHash('sha256').update(fs.readFileSync(filePath)).digest('hex');
}

function inspectGlbMetadata(glbPath: string): { animations: string[]; bboxHeight?: number } | null {
  try {
    const buf = fs.readFileSync(glbPath);
    if (buf.length < 20) return null;
    if (buf.toString('ascii', 0, 4) !== 'glTF') return null;
    const chunkLen = buf.readUInt32LE(12);
    const chunkType = buf.readUInt32LE(16);
    if (chunkType !== 0x4e4f534a) return null;
    const gltf = JSON.parse(buf.subarray(20, 20 + chunkLen).toString('utf-8')) as {
      animations?: Array<{ name?: string }>;
      accessors?: Array<{ min?: number[]; max?: number[] }>;
      meshes?: Array<{ primitives?: Array<{ attributes?: Record<string, number> }> }>;
    };
    const animations = (gltf.animations ?? []).map((a, idx) => a.name || `anim_${idx}`);
    let minY = Infinity;
    let maxY = -Infinity;
    for (const mesh of gltf.meshes ?? []) {
      for (const prim of mesh.primitives ?? []) {
        const posIdx = prim.attributes?.['POSITION'];
        if (typeof posIdx === 'number') {
          const acc = gltf.accessors?.[posIdx];
          if (acc?.min && acc.max && acc.min.length === 3 && acc.max.length === 3) {
            minY = Math.min(minY, acc.min[1]!);
            maxY = Math.max(maxY, acc.max[1]!);
          }
        }
      }
    }
    return {
      animations,
      bboxHeight: Number.isFinite(minY) && Number.isFinite(maxY) ? maxY - minY : undefined,
    };
  } catch {
    return null;
  }
}

function collectUiIds(node: UINodeSpec, out: Set<string>, dupes: string[]): void {
  if (out.has(node.id)) dupes.push(node.id);
  out.add(node.id);
  for (const child of node.children ?? []) {
    collectUiIds(child, out, dupes);
  }
}

function resolveGameAssetPath(gameDir: string, assetPath: string): string {
  const clean = assetPath.replace(/^\/+/, '');
  const direct = path.join(gameDir, clean);
  if (fs.existsSync(direct)) return direct;
  const inPublic = path.join(gameDir, 'public', clean);
  if (fs.existsSync(inPublic)) return inPublic;
  return direct;
}

export function checkSmitharnessProject(
  repoDir: string,
  options: { skipTypecheck?: boolean } = {},
): ProjectCheckResult {
  const absRepo = path.resolve(repoDir);
  const gameDir = path.join(absRepo, 'game');
  const issues: CheckIssue[] = [];
  let checkedFiles = 0;
  let space = '3d';
  let parsedConfig: ReturnType<typeof EngineConfigSchema.parse> | null = null;

  const rel = (p: string) => path.relative(absRepo, p).replace(/\\/g, '/');

  const configPath = path.join(gameDir, 'engine.config.json');
  if (!fs.existsSync(configPath)) {
    return {
      passed: false,
      engine: 'smitharness',
      space,
      checkedFiles: 0,
      typecheckOk: false,
      issues: [{ code: 'MISSING_CONFIG', file: 'game/engine.config.json', message: 'game/engine.config.json is missing' }],
    };
  }

  checkedFiles += 1;
  const cfgRaw = readJsonFile(configPath);
  if (!cfgRaw.ok) {
    issues.push({ code: 'INVALID_JSON', file: rel(configPath), message: cfgRaw.error });
  } else {
    const parsed = EngineConfigSchema.safeParse(cfgRaw.data);
    if (!parsed.success) {
      for (const zErr of parsed.error.issues) {
        issues.push({
          code: 'SCHEMA_CONFIG',
          file: rel(configPath),
          message: `${zErr.path.join('.') || '<root>'}: ${zErr.message}`,
        });
      }
    } else {
      parsedConfig = parsed.data;
      space = parsed.data.space;
    }
  }

  // 2. Asset manifest
  let manifest: AssetManifest = { schemaVersion: 1, models: {}, sprites: {}, atlases: {}, audio: {} };
  const glbClipsByModel = new Map<string, { animations: string[]; bboxHeight?: number }>();
  const manifestPath = path.join(gameDir, 'assets.manifest.json');
  if (fs.existsSync(manifestPath)) {
    checkedFiles += 1;
    const raw = readJsonFile(manifestPath);
    if (!raw.ok) {
      issues.push({ code: 'INVALID_JSON', file: rel(manifestPath), message: raw.error });
    } else {
      const parsed = AssetManifestSchema.safeParse(raw.data);
      if (!parsed.success) {
        for (const zErr of parsed.error.issues) {
          issues.push({
            code: 'SCHEMA_ASSETS',
            file: rel(manifestPath),
            message: `${zErr.path.join('.') || '<root>'}: ${zErr.message}`,
          });
        }
      } else {
        manifest = parsed.data;
        // Verify model files, GLB animations & optional export sync
        for (const [modelId, m] of Object.entries(manifest.models)) {
          const full = resolveGameAssetPath(gameDir, m.path);
          if (!fs.existsSync(full)) {
            issues.push({
              code: 'MISSING_ASSET',
              file: rel(manifestPath),
              message: `Model "${modelId}" file not found: ${m.path}`,
            });
            continue;
          }
          if (full.toLowerCase().endsWith('.glb')) {
            const meta = inspectGlbMetadata(full);
            if (!meta) {
              issues.push({ code: 'INVALID_GLB', file: rel(full), message: `Model "${modelId}" is not a valid glTF 2.0 GLB` });
            } else {
              glbClipsByModel.set(modelId, meta);
              for (const reqAnim of m.animations) {
                if (!meta.animations.includes(reqAnim)) {
                  issues.push({
                    code: 'MISSING_GLB_CLIP',
                    file: rel(manifestPath),
                    message: `Model "${modelId}" declares animation "${reqAnim}" not found in GLB (found: ${meta.animations.join(', ') || 'none'})`,
                  });
                }
              }
            }
          }
          if (m.sourceExport) {
            const srcPath = path.join(absRepo, m.sourceExport);
            if (!fs.existsSync(srcPath) || sha256File(srcPath) !== sha256File(full)) {
              issues.push({
                code: 'ASSET_SYNC_MISMATCH',
                file: rel(manifestPath),
                message: `Model "${modelId}" is out of sync with ${m.sourceExport}`,
              });
            }
          }
        }
        // Verify sprites, atlases, audio exist
        for (const [sid, sp] of Object.entries(manifest.sprites)) {
          const full = resolveGameAssetPath(gameDir, sp.path);
          if (!fs.existsSync(full)) {
            issues.push({ code: 'MISSING_ASSET', file: rel(manifestPath), message: `Sprite "${sid}" missing: ${sp.path}` });
          }
        }
        for (const [aid, at] of Object.entries(manifest.atlases)) {
          const full = resolveGameAssetPath(gameDir, at.path);
          if (!fs.existsSync(full)) {
            issues.push({ code: 'MISSING_ASSET', file: rel(manifestPath), message: `Atlas "${aid}" missing: ${at.path}` });
          }
        }
        for (const [auId, au] of Object.entries(manifest.audio)) {
          const full = resolveGameAssetPath(gameDir, au.path);
          if (!fs.existsSync(full)) {
            issues.push({ code: 'MISSING_ASSET', file: rel(manifestPath), message: `Audio "${auId}" missing: ${au.path}` });
          } else if (au.sourceExport) {
            const srcPath = path.join(absRepo, au.sourceExport);
            if (!fs.existsSync(srcPath) || sha256File(srcPath) !== sha256File(full)) {
              issues.push({
                code: 'ASSET_SYNC_MISMATCH',
                file: rel(manifestPath),
                message: `Audio "${auId}" is out of sync with ${au.sourceExport}`,
              });
            }
          }
        }
      }
    }
  }

  // 3. Prefabs
  const prefabs = new Map<string, PrefabSpec>();
  const prefabsDir = path.join(gameDir, 'prefabs');
  if (fs.existsSync(prefabsDir)) {
    for (const entry of fs.readdirSync(prefabsDir).filter((f) => f.endsWith('.json'))) {
      const fp = path.join(prefabsDir, entry);
      checkedFiles += 1;
      const raw = readJsonFile(fp);
      if (!raw.ok) {
        issues.push({ code: 'INVALID_JSON', file: rel(fp), message: raw.error });
        continue;
      }
      const parsed = PrefabSchema.safeParse(raw.data);
      if (!parsed.success) {
        for (const zErr of parsed.error.issues) {
          issues.push({ code: 'SCHEMA_PREFAB', file: rel(fp), message: `${zErr.path.join('.')}: ${zErr.message}` });
        }
        continue;
      }
      prefabs.set(parsed.data.id, parsed.data);
      validateVisualAndPhysicsLinks(parsed.data.id, rel(fp), parsed.data.visual, parsed.data.physics, manifest, glbClipsByModel, issues);
    }
  }

  // 4. Worlds
  const worldsDir = path.join(gameDir, 'worlds');
  const worlds: WorldSpec[] = [];
  if (fs.existsSync(worldsDir)) {
    for (const entry of fs.readdirSync(worldsDir).filter((f) => f.endsWith('.json'))) {
      const fp = path.join(worldsDir, entry);
      checkedFiles += 1;
      const raw = readJsonFile(fp);
      if (!raw.ok) {
        issues.push({ code: 'INVALID_JSON', file: rel(fp), message: raw.error });
        continue;
      }
      const parsed = WorldSchema.safeParse(raw.data);
      if (!parsed.success) {
        for (const zErr of parsed.error.issues) {
          issues.push({ code: 'SCHEMA_WORLD', file: rel(fp), message: `${zErr.path.join('.')}: ${zErr.message}` });
        }
        continue;
      }
      worlds.push(parsed.data);
      const seenEntityIds = new Set<string>();
      for (const ent of parsed.data.entities) {
        if (seenEntityIds.has(ent.id)) {
          issues.push({ code: 'DUPLICATE_ENTITY', file: rel(fp), message: `Duplicate entity id "${ent.id}"` });
        }
        seenEntityIds.add(ent.id);
        if (ent.prefab && !prefabs.has(ent.prefab)) {
          issues.push({
            code: 'UNKNOWN_PREFAB',
            file: rel(fp),
            message: `Entity "${ent.id}" references missing prefab "${ent.prefab}"`,
          });
        }
        const pf = ent.prefab ? prefabs.get(ent.prefab) : undefined;
        validateVisualAndPhysicsLinks(
          ent.id,
          rel(fp),
          ent.visual ?? pf?.visual,
          ent.physics ?? pf?.physics,
          manifest,
          glbClipsByModel,
          issues,
        );
      }
    }
  } else {
    issues.push({ code: 'MISSING_WORLDS', file: 'game/worlds', message: 'game/worlds directory missing' });
  }

  // 5. UI Screens (validate duplicate data-ui-id per screen, while pooling all valid IDs for qa_script checks)
  const uiIds = new Set<string>();
  const uiScreenIds = new Set<string>();
  const uiDir = path.join(gameDir, 'ui');
  if (fs.existsSync(uiDir)) {
    for (const entry of fs.readdirSync(uiDir).filter((f) => f.endsWith('.json'))) {
      const fp = path.join(uiDir, entry);
      checkedFiles += 1;
      const raw = readJsonFile(fp);
      if (!raw.ok) {
        issues.push({ code: 'INVALID_JSON', file: rel(fp), message: raw.error });
        continue;
      }
      const parsed = UIScreenSchema.safeParse(raw.data);
      if (!parsed.success) {
        for (const zErr of parsed.error.issues) {
          issues.push({ code: 'SCHEMA_UI', file: rel(fp), message: `${zErr.path.join('.')}: ${zErr.message}` });
        }
        continue;
      }
      const screen: UIScreenSpec = parsed.data;
      uiScreenIds.add(screen.id);
      const screenIds = new Set<string>();
      const dupes: string[] = [];
      collectUiIds(screen.root, screenIds, dupes);
      for (const sid of screenIds) {
        uiIds.add(sid);
      }
      for (const d of dupes) {
        issues.push({ code: 'DUPLICATE_UI_ID', file: rel(fp), message: `Duplicate data-ui-id "${d}"` });
      }
    }
  }

  if (parsedConfig) {
    if (worlds.length > 0 && !worlds.some((w) => w.id === parsedConfig.initialWorld)) {
      issues.push({
        code: 'MISSING_INITIAL_WORLD',
        file: rel(configPath),
        message: `initialWorld "${parsedConfig.initialWorld}" not found in game/worlds/`,
      });
    }
    if (parsedConfig.initialUi && !uiScreenIds.has(parsedConfig.initialUi)) {
      issues.push({
        code: 'MISSING_INITIAL_UI',
        file: rel(configPath),
        message: `initialUi "${parsedConfig.initialUi}" not found in game/ui/`,
      });
    }
  }

  // 6. Optional .smitharness/qa_script.json semantic check
  const qaPath = path.join(absRepo, '.smitharness', 'qa_script.json');
  if (fs.existsSync(qaPath)) {
    checkedFiles += 1;
    const raw = readJsonFile(qaPath);
    if (!raw.ok) {
      issues.push({ code: 'INVALID_JSON', file: rel(qaPath), message: raw.error });
    } else {
      const parsed = QAScriptSchema.safeParse(raw.data);
      if (!parsed.success) {
        for (const zErr of parsed.error.issues) {
          issues.push({ code: 'SCHEMA_QA', file: rel(qaPath), message: `${zErr.path.join('.')}: ${zErr.message}` });
        }
      } else if (uiIds.size > 0) {
        for (const step of parsed.data.steps) {
          if (step.action === 'click_ui' && !uiIds.has(step.ui_id)) {
            issues.push({
              code: 'UNKNOWN_UI_ID',
              file: rel(qaPath),
              message: `qa_script click_ui references unknown ui_id "${step.ui_id}"`,
            });
          }
        }
      }
    }
  }

  // 7. TypeScript typecheck on game/src when tsconfig.json exists
  let typecheckOk = true;
  const tsconfigPath = path.join(gameDir, 'tsconfig.json');
  if (!options.skipTypecheck && fs.existsSync(tsconfigPath)) {
    const tscJs = findTscBinary(gameDir, absRepo);
    if (!tscJs) {
      typecheckOk = false;
      issues.push({
        code: 'TS_MISSING',
        file: 'game/tsconfig.json',
        message: 'TypeScript compiler (tsc) not found in game/node_modules or engine/node_modules',
      });
    } else {
      const res = spawnSync(process.execPath, [tscJs, '--noEmit', '-p', tsconfigPath], {
        cwd: gameDir,
        encoding: 'utf-8',
      });
      if (res.status !== 0) {
        typecheckOk = false;
        const lines = `${res.stdout}\n${res.stderr}`
          .split(/\r?\n/)
          .map((s) => s.trim())
          .filter(Boolean)
          .slice(0, 12);
        for (const ln of lines) {
          issues.push({ code: 'TS_ERROR', file: 'game/src', message: ln });
        }
      }
    }
  }

  return {
    passed: issues.length === 0 && typecheckOk,
    engine: 'smitharness',
    space,
    checkedFiles,
    typecheckOk,
    issues,
  };
}

function validateVisualAndPhysicsLinks(
  ownerId: string,
  relFile: string,
  visual: PrefabSpec['visual'],
  physics: PrefabSpec['physics'],
  manifest: AssetManifest,
  glbClipsByModel: Map<string, { animations: string[]; bboxHeight?: number }>,
  issues: CheckIssue[],
): void {
  if (!visual) return;
  if (visual.kind === 'mesh') {
    const model = manifest.models[visual.modelId];
    if (!model) {
      issues.push({
        code: 'UNKNOWN_MODEL',
        file: relFile,
        message: `"${ownerId}" references unknown modelId "${visual.modelId}"`,
      });
    } else if (visual.clip) {
      const meta = glbClipsByModel.get(visual.modelId);
      if (meta && !meta.animations.includes(visual.clip)) {
        issues.push({
          code: 'UNKNOWN_ANIM_CLIP',
          file: relFile,
          message: `"${ownerId}" references animation clip "${visual.clip}" missing from GLB "${visual.modelId}"`,
        });
      }
    }
    // Sanity bounds check between GLB height and physics collider height
    if (physics && !physics.ignoreBoundsMismatch) {
      const meta = glbClipsByModel.get(visual.modelId);
      const glbHeight = meta?.bboxHeight ?? model?.expectedHeightM;
      const colHeight = colliderHeight(physics.collider);
      if (glbHeight && glbHeight > 0.05 && colHeight && colHeight > 0.05) {
        const ratio = Math.max(glbHeight / colHeight, colHeight / glbHeight);
        if (ratio > 3.5) {
          issues.push({
            code: 'BOUNDS_MISMATCH',
            file: relFile,
            message: `"${ownerId}" collider height (${colHeight.toFixed(2)}m) mismatches model "${visual.modelId}" height (${glbHeight.toFixed(2)}m)`,
            hint: 'Align collider size to model bounds or set physics.ignoreBoundsMismatch=true.',
          });
        }
      }
    }
  } else if (visual.kind === 'sprite' && !manifest.sprites[visual.spriteId]) {
    issues.push({
      code: 'UNKNOWN_SPRITE',
      file: relFile,
      message: `"${ownerId}" references unknown spriteId "${visual.spriteId}"`,
    });
  } else if (visual.kind === 'spriteAnimator') {
    const atlas = manifest.atlases[visual.atlasId];
    if (!atlas) {
      issues.push({
        code: 'UNKNOWN_ATLAS',
        file: relFile,
        message: `"${ownerId}" references unknown atlasId "${visual.atlasId}"`,
      });
    } else if (!atlas.clips[visual.clip]) {
      issues.push({
        code: 'UNKNOWN_ATLAS_CLIP',
        file: relFile,
        message: `"${ownerId}" references unknown clip "${visual.clip}" on atlas "${visual.atlasId}"`,
      });
    }
  }
}

function colliderHeight(c: NonNullable<PrefabSpec['physics']>['collider']): number | undefined {
  switch (c.shape) {
    case 'box':
      return c.halfExtents[1] * 2;
    case 'box2d':
      return c.halfExtents[1] * 2;
    case 'sphere':
    case 'circle2d':
      return c.radius * 2;
    case 'capsule':
      return (c.halfHeight + c.radius) * 2;
  }
}

function findTscBinary(gameDir: string, repoDir: string): string | null {
  const candidates = [
    path.join(gameDir, 'node_modules', 'typescript', 'bin', 'tsc'),
    path.join(repoDir, 'node_modules', 'typescript', 'bin', 'tsc'),
    path.resolve(import.meta.dirname, '..', '..', 'node_modules', 'typescript', 'bin', 'tsc'),
  ];
  for (const c of candidates) {
    if (fs.existsSync(c)) return c;
  }
  return null;
}
