/**
 * This file is generated from gameevents/sport/flag_football_5v5.json by
 * packages/ls-client/scripts/generate-vocabulary.mjs. Do not edit it by hand;
 * run `npm run generate:vocabulary` and commit the result.
 */

export const EVENTS = {
  touchdown: { wire: 'Touchdown', label: 'Touchdown' },
  pat1: { wire: '1-Extra-Punkt', label: '1-Extra-Punkt' },
  pat2: { wire: '2-Extra-Punkte', label: '2-Extra-Punkte' },
  overtime: { wire: 'Overtime', label: 'Overtime' },
  safety1: { wire: 'Safety (+1)', label: 'Safety (+1)' },
  safety2: { wire: 'Safety (+2)', label: 'Safety (+2)' },
  turnover: { wire: 'Turnover', label: 'Turnover' },
  interception: { wire: 'Interception', label: 'Interception' },
  first_down: { wire: 'First Down', label: 'First Down' },
  penalty: { wire: 'Strafe', label: 'Strafe' },
  clock: { wire: 'Spielzeit', label: 'Spielzeit' },
  timeout: { wire: 'Auszeit', label: 'Auszeit' },
  period_start: { wire: 'Spiel gestartet', label: 'Spiel gestartet' },
  period_half: { wire: '2. Halbzeit gestartet', label: '2. Halbzeit gestartet' },
  period_overtime: { wire: 'Overtime startet', label: 'Overtime startet' },
  period_end: { wire: 'Spiel beendet', label: 'Spiel beendet' },
  pass: { wire: 'Pass', label: 'Pass' },
  pass_incomplete: { wire: 'Pass unvollständig', label: 'Pass unvollständig' },
  run: { wire: 'Run', label: 'Run' },
  sack: { wire: 'Sack', label: 'Sack' },
  challenge: { wire: 'Challenge', label: 'Challenge' },
  field_position: { wire: 'Feldposition', label: 'Feldposition' },
} as const;

export type EventCode = keyof typeof EVENTS;

export const EVENT_CODES = [
  'touchdown',
  'pat1',
  'pat2',
  'overtime',
  'safety1',
  'safety2',
  'turnover',
  'interception',
  'first_down',
  'penalty',
  'clock',
  'timeout',
  'period_start',
  'period_half',
  'period_overtime',
  'period_end',
  'pass',
  'pass_incomplete',
  'run',
  'sack',
  'challenge',
  'field_position',
] as const;

/** The persisted `TeamLog.event` name of a stable code. */
export function wireOf(code: EventCode): string {
  return EVENTS[code].wire;
}

/** The display label of a stable code. */
export function labelOf(code: EventCode): string {
  return EVENTS[code].label;
}

/** The stable catalog key of a code (`event.<code>`). */
export function eventLabelKey(code: EventCode): string {
  return `event.${code}`;
}
