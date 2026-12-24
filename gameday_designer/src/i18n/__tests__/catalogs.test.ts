/**
 * The German and English catalogs stay complete.
 *
 * Tests run in English, so an untranslated German entry or a key that exists
 * in no catalog is invisible to every component test. These checks catch both.
 */
import { describe, expect, it } from 'vitest';

import deDomain from '../locales/de/domain.json';
import deError from '../locales/de/error.json';
import deModal from '../locales/de/modal.json';
import deUi from '../locales/de/ui.json';
import deValidation from '../locales/de/validation.json';
import enDomain from '../locales/en/domain.json';
import enError from '../locales/en/error.json';
import enModal from '../locales/en/modal.json';
import enUi from '../locales/en/ui.json';
import enValidation from '../locales/en/validation.json';

type Tree = { [key: string]: string | Tree };

const flatten = (tree: Tree, prefix: string): [string, string][] =>
  Object.entries(tree).flatMap(([key, value]) =>
    typeof value === 'string' ? [[prefix + key, value]] : flatten(value, `${prefix}${key}.`)
  );

const catalog = (namespaces: Record<string, Tree>): Map<string, string> =>
  new Map(Object.entries(namespaces).flatMap(([ns, tree]) => flatten(tree, `${ns}:`)));

const de = catalog({ ui: deUi, domain: deDomain, validation: deValidation, modal: deModal, error: deError });
const en = catalog({ ui: enUi, domain: enDomain, validation: enValidation, modal: enModal, error: enError });

/** Words that really are the same in both languages. */
const SAME_IN_BOTH = new Set([
  'domain:team',
  'domain:teams',
  'domain:minute',
  'modal:swissAdjust.autoField',
  'modal:swissControl.teamColumn',
  'ui:gameProgress.card.live',
  'ui:gameProgress.card.minutesUntil',
  'ui:label.dashboard',
  'ui:label.in',
  'ui:label.links',
  'ui:label.ranking',
  'ui:label.stage',
  'ui:label.start',
  'ui:label.teams',
  'ui:label.url',
  'ui:notification.designer.titleExport',
  'ui:saveTemplate.scopeGlobal',
  'ui:templateLibrary.filterCommunity',
  'ui:templateList.community',
  'ui:templatePreview.community',
  'ui:templatePreview.teams',
]);

const sources = import.meta.glob<string>(['../../**/*.{ts,tsx}', '!**/__tests__/**'], {
  query: '?raw',
  import: 'default',
  eager: true,
});

describe('translation catalogs', () => {
  it('have the same keys in German and English', () => {
    expect([...de.keys()].sort()).toEqual([...en.keys()].sort());
  });

  it('have a German text for every entry', () => {
    const untranslated = [...de]
      .filter(([key, text]) => /[A-Za-z]{2}/.test(text) && text === en.get(key) && !SAME_IN_BOTH.has(key))
      .map(([key]) => key);
    expect(untranslated).toEqual([]);
  });

  it('contain every key the source uses', () => {
    const used = new Set(
      Object.values(sources).flatMap((source) =>
        [...source.matchAll(/\bt\(\s*['"]((?:ui|domain|validation|modal|error):[\w.]+)['"]/g)].map(
          (match) => match[1]
        )
      )
    );
    expect(used.size).toBeGreaterThan(100);
    const missing = [...used].filter((key) => !en.has(key) && !en.has(`${key}_other`));
    expect(missing).toEqual([]);
  });
});
