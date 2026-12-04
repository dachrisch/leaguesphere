/**
 * The event vocabulary as scorecard_v2 reads it (Phase 8, V3a).
 *
 * `ls-client` generates the vocabulary from the sport definition
 * (`gameevents/sport/flag_football_5v5.json`): a stable code per event, the
 * wire name `TeamLog.event` stores and the label the officials read. The app
 * keeps no event-name literal of its own: it compares stored rows with
 * {@link WIRE}, switches on {@link codeOf} and shows {@link LABEL}.
 *
 * The wire names are stored data and must stay byte-identical; the
 * characterization tests under `src/__tests__/vocabulary/` pin them.
 */
import { EVENTS, type EventCode } from "ls-client";

export type { EventCode } from "ls-client";

const CODES = Object.keys(EVENTS) as EventCode[];

/** The stored wire name of every code, typed as its literal. */
export const WIRE = Object.fromEntries(
  CODES.map((code) => [code, EVENTS[code].wire]),
) as { readonly [C in EventCode]: (typeof EVENTS)[C]["wire"] };

/** The display label of every code, typed as its literal. */
export const LABEL = Object.fromEntries(
  CODES.map((code) => [code, EVENTS[code].label]),
) as { readonly [C in EventCode]: (typeof EVENTS)[C]["label"] };

const CODE_OF_WIRE = new Map<string, EventCode>(
  CODES.map((code) => [EVENTS[code].wire, code]),
);

/** The code of a stored wire name, or `null` for a name outside the vocabulary. */
export function codeOf(wire: string): EventCode | null {
  return CODE_OF_WIRE.get(wire) ?? null;
}

/** The wire names of `codes`, for membership tests on stored rows. */
export function wiresOf(...codes: EventCode[]): Set<string> {
  return new Set(codes.map((code) => WIRE[code]));
}

/** The old app's safety row: no points in its name, outside the vocabulary. */
export const LEGACY_SAFETY = "Safety";

/**
 * The submission that starts the overtime. The server stores its row as
 * {@link WIRE}`.period_overtime`; this name only travels from the sheet to the
 * envelope builder.
 */
export const START_OVERTIME = "Overtime starten";
