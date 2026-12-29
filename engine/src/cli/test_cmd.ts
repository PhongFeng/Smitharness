import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';

export interface ProjectTestResult {
  passed: boolean;
  testDetails: Record<string, unknown>;
  errors: string[];
}

function findVitestBinary(gameDir: string, repoDir: string): string | null {
  const candidates = [
    path.join(gameDir, 'node_modules', 'vitest', 'vitest.mjs'),
    path.join(repoDir, 'node_modules', 'vitest', 'vitest.mjs'),
    path.resolve(import.meta.dirname, '..', '..', 'node_modules', 'vitest', 'vitest.mjs'),
  ];
  for (const c of candidates) {
    if (fs.existsSync(c)) return c;
  }
  return null;
}

export function runSmitharnessProjectTests(repoDir: string): ProjectTestResult {
  const absRepo = path.resolve(repoDir);
  const gameDir = path.join(absRepo, 'game');
  const testsDir = path.join(gameDir, 'tests');
  const errors: string[] = [];
  let testDetails: Record<string, unknown> = {};

  if (!fs.existsSync(testsDir)) {
    return { passed: true, testDetails: { passed: true, total: 0, note: 'no tests directory' }, errors: [] };
  }

  // Prefer standalone compiled/node-runnable script game/tests/run_tests.mjs if present, else Vitest
  const standaloneMjs = path.join(testsDir, 'run_tests.mjs');
  let res;
  if (fs.existsSync(standaloneMjs)) {
    res = spawnSync(process.execPath, [standaloneMjs], { cwd: gameDir, encoding: 'utf-8' });
  } else {
    const vitestBin = findVitestBinary(gameDir, absRepo);
    if (!vitestBin) {
      return {
        passed: false,
        testDetails: {},
        errors: ['vitest binary not found (install dependencies in game/ or engine/)'],
      };
    }
    res = spawnSync(process.execPath, [vitestBin, 'run', '--dir', gameDir], {
      cwd: gameDir,
      encoding: 'utf-8',
    });
  }

  const combined = `${res.stdout ?? ''}\n${res.stderr ?? ''}`;
  for (const line of combined.split(/\r?\n/)) {
    const idx = line.indexOf('SMITHARNESS_TESTS_JSON:');
    if (idx >= 0) {
      try {
        testDetails = JSON.parse(line.slice(idx + 'SMITHARNESS_TESTS_JSON:'.length).trim()) as Record<string, unknown>;
      } catch {
        // ignore malformed json line
      }
    }
  }

  if (res.status !== 0) {
    const tail = combined
      .split(/\r?\n/)
      .map((s) => s.trim())
      .filter(Boolean)
      .slice(-15);
    errors.push(`Project tests exited with code ${res.status}`, ...tail);
  }

  const jsonPassed = testDetails['passed'] === undefined ? true : Boolean(testDetails['passed']);
  const passed = res.status === 0 && jsonPassed;
  return { passed, testDetails, errors };
}
