#!/usr/bin/env node
/**
 * Check that an app's German and English i18n catalogs contain the same keys.
 *
 * Usage:
 *   node ../packages/ls-i18n/scripts/check-parity.mjs .        (from an app dir)
 *   npm --prefix packages/ls-i18n run check:parity -- --app journey_dashboard
 *
 * Exits 0 when both languages have identical key sets, 1 when keys are missing
 * on either side (including plural forms such as `_one`/`_other`), and 2 on a
 * usage or catalog error.
 */
import { existsSync } from 'node:fs';
import { readFile, readdir } from 'node:fs/promises';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

export const SOURCE_LANGUAGE = 'de';
export const TARGET_LANGUAGE = 'en';
export const CATALOG_PATH = ['src', 'i18n', 'locales'];

/** Collect every leaf key of a nested catalog, joined with dots. */
export function flattenKeys(value, prefix = '', keys = []) {
  if (value !== null && typeof value === 'object' && !Array.isArray(value)) {
    for (const [key, child] of Object.entries(value)) {
      flattenKeys(child, prefix === '' ? key : `${prefix}.${key}`, keys);
    }
  } else {
    keys.push(prefix);
  }
  return keys;
}

/** Compare two catalogs by leaf key. */
export function compareCatalogs(source, target) {
  const sourceKeys = new Set(flattenKeys(source));
  const targetKeys = new Set(flattenKeys(target));
  return {
    missingInTarget: [...sourceKeys].filter((key) => !targetKeys.has(key)).sort(),
    missingInSource: [...targetKeys].filter((key) => !sourceKeys.has(key)).sort(),
  };
}

async function readCatalog(directory, namespace) {
  const file = path.join(directory, `${namespace}.json`);
  if (!existsSync(file)) {
    return {};
  }
  return JSON.parse(await readFile(file, 'utf8'));
}

async function listNamespaces(directory) {
  if (!existsSync(directory)) {
    return [];
  }
  const entries = await readdir(directory);
  return entries.filter((entry) => entry.endsWith('.json')).sort();
}

/** Compare the de and en catalogs of an app directory. */
export async function checkAppParity(appDir) {
  const localesDir = path.join(appDir, ...CATALOG_PATH);
  const sourceDir = path.join(localesDir, SOURCE_LANGUAGE);
  const targetDir = path.join(localesDir, TARGET_LANGUAGE);
  if (!existsSync(sourceDir)) {
    return {
      appDir,
      ok: false,
      error: `no ${SOURCE_LANGUAGE} catalogs found at ${sourceDir}`,
      namespaces: [],
    };
  }

  const sourceFiles = await listNamespaces(sourceDir);
  const targetFiles = await listNamespaces(targetDir);
  const namespaces = [];
  let keyCount = 0;
  for (const file of [...new Set([...sourceFiles, ...targetFiles])].sort()) {
    const namespace = file.replace(/\.json$/, '');
    const source = await readCatalog(sourceDir, namespace);
    const target = await readCatalog(targetDir, namespace);
    const { missingInTarget, missingInSource } = compareCatalogs(source, target);
    keyCount += flattenKeys(source).length;
    if (missingInTarget.length > 0 || missingInSource.length > 0) {
      namespaces.push({ namespace, missingInTarget, missingInSource });
    }
  }

  return {
    appDir,
    ok: namespaces.length === 0,
    namespaces,
    keyCount,
  };
}

/** Render a parity report for the terminal. */
export function formatReport(report) {
  if (report.error !== undefined) {
    return `i18n parity: ${report.error}`;
  }
  if (report.ok) {
    return `i18n parity: ${SOURCE_LANGUAGE} and ${TARGET_LANGUAGE} match (${report.keyCount} keys)`;
  }
  const lines = [`i18n parity: ${SOURCE_LANGUAGE} and ${TARGET_LANGUAGE} differ`];
  for (const { namespace, missingInTarget, missingInSource } of report.namespaces) {
    if (missingInTarget.length > 0) {
      lines.push(`  ${namespace}: missing in ${TARGET_LANGUAGE}:`);
      for (const key of missingInTarget) {
        lines.push(`    ${key}`);
      }
    }
    if (missingInSource.length > 0) {
      lines.push(`  ${namespace}: missing in ${SOURCE_LANGUAGE}:`);
      for (const key of missingInSource) {
        lines.push(`    ${key}`);
      }
    }
  }
  return lines.join('\n');
}

/** Parse the CLI arguments into a raw app directory (not yet resolved). */
export function parseArgs(argv) {
  const positional = [];
  let appDir = null;
  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index];
    if (arg === '--app') {
      const value = argv[index + 1];
      if (value === undefined) {
        return { error: 'missing value for --app' };
      }
      appDir = value;
      index += 1;
    } else if (arg.startsWith('--')) {
      return { error: `unknown option: ${arg}` };
    } else {
      positional.push(arg);
    }
  }
  if (appDir !== null && positional.length > 0) {
    return { error: 'pass either an app directory or --app, not both' };
  }
  const target = appDir ?? positional[0];
  if (target === undefined) {
    return { error: 'usage: check-parity.mjs <app-dir> | --app <app-dir>' };
  }
  return { appDir: target };
}

/**
 * Resolve a raw app directory. The first candidate that actually holds
 * catalogs wins, so both `npm --prefix <app> run i18n:check` (cwd is the app)
 * and `npm --prefix packages/ls-i18n run check:parity -- --app <app>` (cwd is
 * the package, INIT_CWD the repo root) work with the same relative argument.
 */
export function resolveAppDir(
  appDir,
  { cwd = process.cwd(), initCwd = process.env.INIT_CWD } = {},
) {
  const candidates = [path.resolve(cwd, appDir)];
  if (initCwd !== undefined && path.resolve(initCwd, appDir) !== candidates[0]) {
    candidates.push(path.resolve(initCwd, appDir));
  }
  return (
    candidates.find((candidate) => existsSync(path.join(candidate, ...CATALOG_PATH))) ??
    candidates[0]
  );
}

/** CLI entry point. Returns the process exit code. */
export async function main(argv = process.argv.slice(2), io = console) {
  const parsed = parseArgs(argv);
  if (parsed.error !== undefined) {
    io.error(`check-parity: ${parsed.error}`);
    return 2;
  }
  const report = await checkAppParity(resolveAppDir(parsed.appDir));
  if (report.error !== undefined) {
    io.error(`check-parity: ${report.error}`);
    return 2;
  }
  if (report.ok) {
    io.log(formatReport(report));
    return 0;
  }
  io.error(formatReport(report));
  return 1;
}

/* v8 ignore start -- CLI entry point, exercised end-to-end by check-parity.test.ts */
if (process.argv[1] !== undefined && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = await main();
}
/* v8 ignore stop */
