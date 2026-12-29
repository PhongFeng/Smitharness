#!/usr/bin/env node
import { buildSmitharnessWebBundle } from './build.js';
import { checkSmitharnessProject } from './check.js';
import { introspectEngineManifest } from './introspect.js';
import { runSmitharnessProjectTests } from './test_cmd.js';

function getArg(args: string[], flag: string, fallback: string): string {
  const idx = args.indexOf(flag);
  if (idx >= 0 && idx + 1 < args.length) {
    return args[idx + 1]!;
  }
  return fallback;
}

export function runCli(argv: string[] = process.argv.slice(2)): number {
  const cmd = argv[0];
  const rest = argv.slice(1);

  if (cmd === 'introspect') {
    console.log(JSON.stringify(introspectEngineManifest(), null, 2));
    return 0;
  }

  if (cmd === 'check') {
    const repo = getArg(rest, '--repo', '.');
    const skipTypecheck = rest.includes('--skip-typecheck');
    const res = checkSmitharnessProject(repo, { skipTypecheck });
    console.log(JSON.stringify(res, null, 2));
    return res.passed ? 0 : 1;
  }

  if (cmd === 'test') {
    const repo = getArg(rest, '--repo', '.');
    const res = runSmitharnessProjectTests(repo);
    console.log(JSON.stringify(res, null, 2));
    return res.passed ? 0 : 1;
  }

  if (cmd === 'build') {
    const repo = getArg(rest, '--repo', '.');
    const out = getArg(rest, '--out', '.smitharness-verify');
    const res = buildSmitharnessWebBundle(repo, out);
    console.log(JSON.stringify(res, null, 2));
    return res.passed ? 0 : 1;
  }

  console.error('Usage: smitharness-engine <check|test|build|introspect> [--repo .] [--out .smitharness-verify]');
  return 2;
}

const isDirectRun =
  typeof process !== 'undefined' &&
  process.argv[1] &&
  (process.argv[1].endsWith('cli/index.js') ||
    process.argv[1].endsWith('cli\\index.js') ||
    process.argv[1].endsWith('smitharness-engine'));

if (isDirectRun) {
  process.exit(runCli());
}
