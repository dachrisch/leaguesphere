import { afterEach, describe, expect, it } from 'vitest';

import i18n from '../../i18n/testConfig';
import { stageDisplayName } from '../stageName';
import type { StageNode } from '../../types/flowchart';

function stage(overrides: Partial<StageNode['data']> = {}): StageNode {
  return {
    id: 'stage-1',
    type: 'stage',
    parentId: 'field-1',
    position: { x: 0, y: 0 },
    data: {
      type: 'stage',
      name: 'Round 2',
      category: 'preliminary',
      stageType: 'STANDARD',
      order: 1,
      ...overrides,
    },
  };
}

describe('stageDisplayName', () => {
  afterEach(async () => {
    await i18n.changeLanguage('en');
  });

  it('renders a generated Swiss round in the active language', async () => {
    const generated = stage({ name: 'Round 2', swissRound: 2 });

    expect(stageDisplayName(generated, i18n.t)).toBe('Round 2');
    await i18n.changeLanguage('de');
    expect(stageDisplayName(generated, i18n.t)).toBe('Runde 2');
  });

  it('keeps a generated stage name the organizer changed', async () => {
    const renamed = stage({
      name: 'Vorrunde Nord',
      swissRound: 2,
      swissField: 1,
    });

    await i18n.changeLanguage('de');
    expect(stageDisplayName(renamed, i18n.t)).toBe('Vorrunde Nord');
  });

  it('keeps names of ordinary stages untouched', async () => {
    const ordinary = stage({ name: 'Finalrunde' });

    await i18n.changeLanguage('de');
    expect(stageDisplayName(ordinary, i18n.t)).toBe('Finalrunde');
  });
});
