// @vitest-environment node
import { execFile } from 'node:child_process';
import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';

import { afterEach, describe, expect, it } from 'vitest';

import {
  CATALOG_PATH,
  checkAppParity,
  compareCatalogs,
  flattenKeys,
  formatReport,
  main,
  parseArgs,
  resolveAppDir,
} from './check-parity.mjs';

const execFileAsync = promisify(execFile);
const script = fileURLToPath(new URL('./check-parity.mjs', import.meta.url));
const roots = [];

async function tempRoot() {
  const root = await mkdtemp(path.join(tmpdir(), 'ls-i18n-parity-'));
  roots.push(root);
  return root;
}

async function writeCatalog(appDir, language, namespace, content) {
  const directory = path.join(appDir, ...CATALOG_PATH, language);
  await mkdir(directory, { recursive: true });
  await writeFile(path.join(directory, `${namespace}.json`), JSON.stringify(content, null, 2));
}

function capture() {
  const lines = { log: [], error: [] };
  return {
    lines,
    io: {
      log: (message) => lines.log.push(message),
      error: (message) => lines.error.push(message),
    },
  };
}

afterEach(async () => {
  await Promise.all(roots.splice(0).map((root) => rm(root, { recursive: true, force: true })));
});

describe('flattenKeys', () => {
  it('joins nested keys with dots', () => {
    expect(flattenKeys({ button: { save: 'Speichern', cancel: 'Abbrechen' }, title: 'Titel' })).toEqual([
      'button.save',
      'button.cancel',
      'title',
    ]);
  });

  it('treats arrays, null and primitives as leaves', () => {
    expect(flattenKeys({ list: ['a', 'b'], empty: null, text: 'x' })).toEqual([
      'list',
      'empty',
      'text',
    ]);
    expect(flattenKeys(null)).toEqual(['']);
  });
});

describe('compareCatalogs', () => {
  it('reports keys missing on either side', () => {
    expect(compareCatalogs({ a: 'A', b: 'B' }, { b: 'B', c: 'C' })).toEqual({
      missingInTarget: ['a'],
      missingInSource: ['c'],
    });
  });

  it('treats a missing plural form as a missing key', () => {
    expect(
      compareCatalogs(
        { items: { count_one: '{{count}} Element', count_other: '{{count}} Elemente' } },
        { items: { count_one: '{{count}} item' } },
      ),
    ).toEqual({ missingInTarget: ['items.count_other'], missingInSource: [] });
  });
});

describe('checkAppParity', () => {
  it('passes when both languages have the same keys', async () => {
    const appDir = await tempRoot();
    await writeCatalog(appDir, 'de', 'ui', { button: { save: 'Speichern' } });
    await writeCatalog(appDir, 'en', 'ui', { button: { save: 'Save' } });

    const report = await checkAppParity(appDir);

    expect(report).toMatchObject({ ok: true, namespaces: [], keyCount: 1 });
  });

  it('fails when de has a key missing in en and en has one missing in de', async () => {
    const appDir = await tempRoot();
    await writeCatalog(appDir, 'de', 'ui', { a: 'A', b: 'B' });
    await writeCatalog(appDir, 'en', 'ui', { b: 'B', c: 'C' });

    const report = await checkAppParity(appDir);

    expect(report.ok).toBe(false);
    expect(report.namespaces).toEqual([
      { namespace: 'ui', missingInTarget: ['a'], missingInSource: ['c'] },
    ]);
  });

  it('fails when a plural form is missing', async () => {
    const appDir = await tempRoot();
    await writeCatalog(appDir, 'de', 'ui', {
      items: { count_one: '{{count}} Element', count_other: '{{count}} Elemente' },
    });
    await writeCatalog(appDir, 'en', 'ui', { items: { count_one: '{{count}} item' } });

    const report = await checkAppParity(appDir);

    expect(report.ok).toBe(false);
    expect(report.namespaces[0].missingInTarget).toEqual(['items.count_other']);
  });

  it('reports every key of a namespace that only exists in one language', async () => {
    const appDir = await tempRoot();
    await writeCatalog(appDir, 'de', 'ui', { title: 'Titel' });

    const report = await checkAppParity(appDir);

    expect(report.namespaces).toEqual([
      { namespace: 'ui', missingInTarget: ['title'], missingInSource: [] },
    ]);
  });

  it('ignores non-JSON files in the catalog directory', async () => {
    const appDir = await tempRoot();
    await writeCatalog(appDir, 'de', 'ui', { title: 'Titel' });
    await writeCatalog(appDir, 'en', 'ui', { title: 'Title' });
    await writeFile(path.join(appDir, ...CATALOG_PATH, 'de', 'README.md'), 'notes');

    expect((await checkAppParity(appDir)).ok).toBe(true);
  });

  it('returns an error when the source catalogs do not exist', async () => {
    const appDir = await tempRoot();

    const report = await checkAppParity(appDir);

    expect(report.ok).toBe(false);
    expect(report.error).toContain('no de catalogs found');
  });
});

describe('formatReport', () => {
  it('formats an error', () => {
    expect(formatReport({ ok: false, error: 'boom', namespaces: [] })).toBe('i18n parity: boom');
  });

  it('formats a matching report', () => {
    expect(formatReport({ ok: true, keyCount: 3, namespaces: [] })).toBe(
      'i18n parity: de and en match (3 keys)',
    );
  });

  it('lists missing keys per namespace and language', () => {
    const report = formatReport({
      ok: false,
      namespaces: [
        { namespace: 'ui', missingInTarget: ['a'], missingInSource: ['c'] },
        { namespace: 'domain', missingInTarget: [], missingInSource: ['teamName'] },
      ],
    });

    expect(report).toBe(
      [
        'i18n parity: de and en differ',
        '  ui: missing in en:',
        '    a',
        '  ui: missing in de:',
        '    c',
        '  domain: missing in de:',
        '    teamName',
      ].join('\n'),
    );
  });
});

describe('parseArgs', () => {
  it('accepts a positional app directory', () => {
    expect(parseArgs(['journey_dashboard'])).toEqual({ appDir: 'journey_dashboard' });
  });

  it('accepts --app', () => {
    expect(parseArgs(['--app', 'share'])).toEqual({ appDir: 'share' });
  });

  it('rejects a missing --app value', () => {
    expect(parseArgs(['--app'])).toEqual({ error: 'missing value for --app' });
  });

  it('rejects unknown options', () => {
    expect(parseArgs(['--verbose'])).toEqual({ error: 'unknown option: --verbose' });
  });

  it('rejects positional and --app together', () => {
    expect(parseArgs(['share', '--app', 'share'])).toEqual({
      error: 'pass either an app directory or --app, not both',
    });
  });

  it('requires an app directory', () => {
    expect(parseArgs([])).toEqual({
      error: 'usage: check-parity.mjs <app-dir> | --app <app-dir>',
    });
  });
});

describe('resolveAppDir', () => {
  it('prefers the current directory when it holds catalogs', async () => {
    const cwd = await tempRoot();
    await writeCatalog(cwd, 'de', 'ui', { title: 'Titel' });
    const initCwd = await tempRoot();
    await writeCatalog(initCwd, 'de', 'ui', { title: 'Titel' });

    expect(resolveAppDir('.', { cwd, initCwd })).toBe(cwd);
  });

  it('falls back to INIT_CWD for --app invoked from the package directory', async () => {
    const cwd = await tempRoot();
    const initCwd = await tempRoot();
    await writeCatalog(path.join(initCwd, 'journey_dashboard'), 'de', 'ui', { title: 'Titel' });

    expect(resolveAppDir('journey_dashboard', { cwd, initCwd })).toBe(
      path.join(initCwd, 'journey_dashboard'),
    );
  });

  it('returns the current-directory candidate when no catalogs exist anywhere', async () => {
    const cwd = await tempRoot();

    expect(resolveAppDir('missing', { cwd, initCwd: undefined })).toBe(path.join(cwd, 'missing'));
  });
});

describe('main', () => {
  it('returns 2 on invalid arguments', async () => {
    const { io, lines } = capture();

    await expect(main([], io)).resolves.toBe(2);
    expect(lines.error[0]).toContain('check-parity: usage:');
  });

  it('returns 2 when the app has no catalogs', async () => {
    const appDir = await tempRoot();
    const { io, lines } = capture();

    await expect(main([appDir], io)).resolves.toBe(2);
    expect(lines.error[0]).toContain('check-parity: no de catalogs found');
  });

  it('returns 0 when the catalogs match', async () => {
    const appDir = await tempRoot();
    await writeCatalog(appDir, 'de', 'ui', { title: 'Titel' });
    await writeCatalog(appDir, 'en', 'ui', { title: 'Title' });
    const { io, lines } = capture();

    await expect(main([appDir], io)).resolves.toBe(0);
    expect(lines.log).toEqual(['i18n parity: de and en match (1 keys)']);
  });

  it('returns 1 and prints the missing keys when the catalogs differ', async () => {
    const appDir = await tempRoot();
    await writeCatalog(appDir, 'de', 'ui', { title: 'Titel' });
    await writeCatalog(appDir, 'en', 'ui', {});
    const { io, lines } = capture();

    await expect(main(['--app', appDir], io)).resolves.toBe(1);
    expect(lines.error[0]).toContain('  ui: missing in en:\n    title');
  });
});

describe('CLI', () => {
  it('exits 0 for matching catalogs', async () => {
    const appDir = await tempRoot();
    await writeCatalog(appDir, 'de', 'ui', { title: 'Titel' });
    await writeCatalog(appDir, 'en', 'ui', { title: 'Title' });

    const { stdout } = await execFileAsync(process.execPath, [script, appDir]);

    expect(stdout).toContain('i18n parity: de and en match');
  });

  it('exits 1 for mismatched catalogs', async () => {
    const appDir = await tempRoot();
    await writeCatalog(appDir, 'de', 'ui', { title: 'Titel' });

    await expect(execFileAsync(process.execPath, [script, appDir])).rejects.toMatchObject({
      code: 1,
    });
  });
});
