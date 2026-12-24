/**
 * Pins the rendered ticker labels (Phase 8, V3b).
 *
 * Adopting the generated vocabulary must not change a single visible string.
 */
import { afterAll, describe, expect, it } from 'vitest';

import i18n from '../../i18n/testConfig';
import { EVENT_META, eventMeta } from '../eventTypes';

const LABELS = {
  touchdown: 'Touchdown',
  extra_point: 'Extrapunkt',
  overtime_score: 'Overtime',
  safety: 'Safety',
  turnover: 'Ballverlust',
  interception: 'Interception',
  first_down: 'First Down',
  penalty: 'Strafe',
  clock: 'Spielzeit',
  timeout: 'Auszeit',
  pass: 'Pass',
  pass_incomplete: 'Pass unvollständig',
  run: 'Lauf',
  sack: 'Sack',
  challenge: 'Challenge',
  field_position: 'Feldposition',
  period_start: 'Kick-Off',
  period_half: 'Halbzeit',
  period_overtime: 'Overtime-Start',
  period_end: 'Spielende',
  other: null,
} as const;

describe('ticker labels', () => {
  it('are unchanged for every backend type', () => {
    for (const [type, label] of Object.entries(LABELS)) {
      expect(EVENT_META[type as keyof typeof EVENT_META].label).toBe(label);
    }
  });
});

describe('eventMeta', () => {
  afterAll(async () => {
    await i18n.changeLanguage('de');
  });

  it('translates the local labels and keeps the vocabulary labels', () => {
    expect(eventMeta('extra_point').label).toBe('Extrapunkt');
    expect(eventMeta('touchdown').label).toBe('Touchdown');
    expect(eventMeta('not-a-type').label).toBeNull();
  });

  it('renders the kick-off label in German from the catalog', async () => {
    await i18n.changeLanguage('de');

    expect(eventMeta('period_start').label).toBe('Kick-Off');
  });

  it('renders every labeled type in English from the catalog', async () => {
    await i18n.changeLanguage('en');

    const expected = {
      touchdown: 'Touchdown',
      extra_point: 'Extra point',
      overtime_score: 'Overtime',
      safety: 'Safety',
      turnover: 'Turnover',
      interception: 'Interception',
      first_down: 'First down',
      penalty: 'Penalty',
      clock: 'Clock',
      timeout: 'Timeout',
      pass: 'Pass',
      pass_incomplete: 'Incomplete pass',
      run: 'Run',
      sack: 'Sack',
      challenge: 'Challenge',
      field_position: 'Field position',
      period_start: 'Kickoff',
      period_half: 'Halftime',
      period_overtime: 'Overtime start',
      period_end: 'End of game',
    };

    for (const [type, label] of Object.entries(expected)) {
      expect(eventMeta(type).label).toBe(label);
    }
    expect(eventMeta('other').label).toBeNull();
  });
});
