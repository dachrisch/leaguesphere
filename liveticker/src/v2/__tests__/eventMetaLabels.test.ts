/**
 * Pins the rendered ticker labels (Phase 8, V3b).
 *
 * Adopting the generated vocabulary must not change a single visible string.
 */
import { EVENT_META, eventMeta } from '../eventTypes';

const LABELS = {
  touchdown: 'Touchdown',
  extra_point: 'Extrapunkt',
  overtime_score: 'Overtime',
  safety: 'Safety',
  turnover: 'Ballabgabe',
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
  period_start: 'Anpfiff',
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
  it('translates the local labels and keeps the vocabulary labels', () => {
    expect(eventMeta('extra_point').label).toBe('Extrapunkt');
    expect(eventMeta('touchdown').label).toBe('Touchdown');
    expect(eventMeta('not-a-type').label).toBeNull();
  });
});
