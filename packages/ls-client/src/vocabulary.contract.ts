/**
 * The event vocabulary contract (Phase 8, V2).
 *
 * Pins the code -> wire -> label mapping the backend's sport definition
 * carries. The generated `vocabulary.ts` must reproduce it byte for byte;
 * wire names are stored data.
 */
export const EXPECTED_EVENTS = {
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
