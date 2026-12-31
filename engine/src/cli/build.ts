import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';
import { spawnSync } from 'node:child_process';
import { EngineConfigSchema } from '../schema/index.js';

export interface ProjectBuildResult {
  passed: boolean;
  zip_path: string;
  web_dir: string;
  bundle_mb: number;
  file_count: number;
  errors: string[];
}

// Pure-Node ZIP builder (DEFLATE, zero external zip CLI dependency)
const CRC_TABLE = (() => {
  const table = new Uint32Array(256);
  for (let i = 0; i < 256; i++) {
    let c = i;
    for (let k = 0; k < 8; k++) {
      c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    }
    table[i] = c >>> 0;
  }
  return table;
})();

function crc32(buf: Buffer): number {
  let c = 0xffffffff;
  for (let i = 0; i < buf.length; i++) {
    c = CRC_TABLE[(c ^ buf[i]!) & 0xff]! ^ (c >>> 8);
  }
  return (c ^ 0xffffffff) >>> 0;
}

function writeZipFromDirectory(srcDir: string, outZipPath: string): number {
  const files: string[] = [];
  const walk = (dir: string): void => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) walk(full);
      else if (entry.isFile()) files.push(full);
    }
  };
  walk(srcDir);
  files.sort();

  const localParts: Buffer[] = [];
  const centralParts: Buffer[] = [];
  let offset = 0;

  for (const fullPath of files) {
    const relName = path.relative(srcDir, fullPath).replace(/\\/g, '/');
    const nameBuf = Buffer.from(relName, 'utf-8');
    const raw = fs.readFileSync(fullPath);
    const compressed = zlib.deflateRawSync(raw, { level: 6 });
    const crc = crc32(raw);

    const localHeader = Buffer.alloc(30);
    localHeader.writeUInt32LE(0x04034b50, 0);
    localHeader.writeUInt16LE(20, 4);
    localHeader.writeUInt16LE(0x0800, 6); // UTF-8 filename flag
    localHeader.writeUInt16LE(8, 8); // DEFLATE
    localHeader.writeUInt16LE(0, 10);
    localHeader.writeUInt16LE(0, 12);
    localHeader.writeUInt32LE(crc, 14);
    localHeader.writeUInt32LE(compressed.length, 18);
    localHeader.writeUInt32LE(raw.length, 22);
    localHeader.writeUInt16LE(nameBuf.length, 26);
    localHeader.writeUInt16LE(0, 28);

    localParts.push(localHeader, nameBuf, compressed);

    const centralHeader = Buffer.alloc(46);
    centralHeader.writeUInt32LE(0x02014b50, 0);
    centralHeader.writeUInt16LE(20, 4);
    centralHeader.writeUInt16LE(20, 6);
    centralHeader.writeUInt16LE(0x0800, 8);
    centralHeader.writeUInt16LE(8, 10);
    centralHeader.writeUInt16LE(0, 12);
    centralHeader.writeUInt16LE(0, 14);
    centralHeader.writeUInt32LE(crc, 16);
    centralHeader.writeUInt32LE(compressed.length, 20);
    centralHeader.writeUInt32LE(raw.length, 24);
    centralHeader.writeUInt16LE(nameBuf.length, 28);
    centralHeader.writeUInt16LE(0, 30);
    centralHeader.writeUInt16LE(0, 32);
    centralHeader.writeUInt16LE(0, 34);
    centralHeader.writeUInt16LE(0, 36);
    centralHeader.writeUInt32LE(0, 38);
    centralHeader.writeUInt32LE(offset, 42);

    centralParts.push(centralHeader, nameBuf);
    offset += localHeader.length + nameBuf.length + compressed.length;
  }

  const centralSize = centralParts.reduce((s, b) => s + b.length, 0);
  const eocd = Buffer.alloc(22);
  eocd.writeUInt32LE(0x06054b50, 0);
  eocd.writeUInt16LE(0, 4);
  eocd.writeUInt16LE(0, 6);
  eocd.writeUInt16LE(files.length, 8);
  eocd.writeUInt16LE(files.length, 10);
  eocd.writeUInt32LE(centralSize, 12);
  eocd.writeUInt32LE(offset, 16);
  eocd.writeUInt16LE(0, 20);

  fs.mkdirSync(path.dirname(outZipPath), { recursive: true });
  fs.writeFileSync(outZipPath, Buffer.concat([...localParts, ...centralParts, eocd]));
  return files.length;
}

function findViteBinary(gameDir: string, repoDir: string): string | null {
  const candidates = [
    path.join(gameDir, 'node_modules', 'vite', 'bin', 'vite.js'),
    path.join(repoDir, 'node_modules', 'vite', 'bin', 'vite.js'),
    path.resolve(import.meta.dirname, '..', '..', 'node_modules', 'vite', 'bin', 'vite.js'),
  ];
  for (const c of candidates) {
    if (fs.existsSync(c)) return c;
  }
  return null;
}

export function buildSmitharnessWebBundle(repoDir: string, outDir: string): ProjectBuildResult {
  const absRepo = path.resolve(repoDir);
  const gameDir = path.join(absRepo, 'game');
  const absOut = path.resolve(outDir);
  const webDir = path.join(absOut, 'web');
  const errors: string[] = [];

  let maxBundleMb = 25;
  const cfgPath = path.join(gameDir, 'engine.config.json');
  if (fs.existsSync(cfgPath)) {
    try {
      const cfg = EngineConfigSchema.parse(JSON.parse(fs.readFileSync(cfgPath, 'utf-8')));
      maxBundleMb = cfg.budgets.maxBundleMb;
    } catch (err) {
      errors.push(`Invalid engine.config.json: ${err instanceof Error ? err.message : String(err)}`);
      return { passed: false, zip_path: '', web_dir: webDir, bundle_mb: 0, file_count: 0, errors };
    }
  }

  const viteBin = findViteBinary(gameDir, absRepo);
  if (!viteBin) {
    errors.push('vite binary not found (install dependencies in game/ or engine/)');
    return { passed: false, zip_path: '', web_dir: webDir, bundle_mb: 0, file_count: 0, errors };
  }

  fs.mkdirSync(webDir, { recursive: true });
  const res = spawnSync(
    process.execPath,
    [viteBin, 'build', '--base', './', '--outDir', webDir, '--emptyOutDir'],
    { cwd: gameDir, encoding: 'utf-8' },
  );
  if (res.status !== 0) {
    errors.push(`Vite build failed (exit ${res.status}): ${(res.stderr || res.stdout || '').trim().slice(0, 600)}`);
    return { passed: false, zip_path: '', web_dir: webDir, bundle_mb: 0, file_count: 0, errors };
  }

  const indexHtml = path.join(webDir, 'index.html');
  if (!fs.existsSync(indexHtml)) {
    errors.push('Built Web bundle missing index.html');
  }

  const zipPath = path.join(absOut, 'web-build.zip');
  const fileCount = writeZipFromDirectory(webDir, zipPath);
  const bundleMb = fs.existsSync(zipPath) ? fs.statSync(zipPath).size / (1024 * 1024) : 0;

  if (bundleMb > maxBundleMb) {
    errors.push(`Web bundle size ${bundleMb.toFixed(2)} MB exceeds budget ${maxBundleMb.toFixed(1)} MB`);
  }

  return {
    passed: errors.length === 0 && fs.existsSync(indexHtml) && fileCount > 0,
    zip_path: fs.existsSync(zipPath) ? zipPath : '',
    web_dir: webDir,
    bundle_mb: Number(bundleMb.toFixed(2)),
    file_count: fileCount,
    errors,
  };
}
