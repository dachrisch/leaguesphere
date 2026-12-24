/**
 * Validation messages receive raw identifiers (`home`, `winner`, ...) as
 * parameters. The catalogs translate them, so no English word ends up in a
 * German sentence.
 */
import { afterEach, describe, expect, it } from 'vitest';

import i18n from '../testConfig';

describe('validation messages with team slots', () => {
  afterEach(async () => {
    await i18n.changeLanguage('en');
  });

  it.each([
    ['home', 'Heim'],
    ['away', 'Gast'],
    ['home and away', 'Heim und Gast'],
  ])('names the missing team connection "%s" in German', async (missing, label) => {
    await i18n.changeLanguage('de');
    expect(i18n.t('validation:incomplete_game_inputs', { game: 'HF1', missing })).toBe(
      `Bei Spiel "HF1" fehlt die Team-Verbindung (${label})`
    );
  });

  it('translates slot and outcome of a reference mismatch', async () => {
    const params = { game: 'P1', refType: 'winner', actualType: 'loser', slot: 'official' };
    await i18n.changeLanguage('de');
    const german = i18n.t('validation:reference_mismatch', params);
    expect(german).toContain('für Schiedsrichter auf "Sieger"');
    expect(german).toContain('"Verlierer"');
    await i18n.changeLanguage('en');
    expect(i18n.t('validation:reference_mismatch', params)).toContain('"winner" of its source game for official');
  });
});
