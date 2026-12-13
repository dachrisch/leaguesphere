/**
 * Event codes from `gameevents/sport/flag_football_5v5.json`.
 *
 * This is a generated snapshot of the sport vocabulary's stable event codes.
 * Do not edit it by hand: `eventKeys.test.ts` compares it with the sport JSON
 * and fails when a code is added, removed or reordered.
 */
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

export type EventCode = (typeof EVENT_CODES)[number];
