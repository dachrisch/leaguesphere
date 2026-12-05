/**
 * What a row is worth, derived from the sport definition.
 *
 * The keys are the row names `TeamLog` stores; the values come from
 * `scoring` in `gameevents/sport/flag_football_5v5.json` (IFAF 2023 R 8-1-1).
 * The backend is authoritative for the real score — this table only previews
 * the next payload while an entry is queued.
 *
 * `DEFAULT_SCORING_VALUES` keeps the numbers the app shipped with, so a device
 * that has not fetched the definition yet still previews correctly.
 */
import type { GameRules } from "../api/rules";
import { WIRE } from "./vocabulary";

/** Row name → points. */
export type ScoringValues = Record<string, number>;

/** IFAF 2023 R 8-1-1; the fallback before the definition arrives. */
export const DEFAULT_SCORING_VALUES: ScoringValues = {
  [WIRE.touchdown]: 6,
  [WIRE.overtime]: 1,
  [WIRE.pat1]: 1,
  [WIRE.safety1]: 1,
  [WIRE.pat2]: 2,
  [WIRE.safety2]: 2,
};

/** The definition's scoring table, or the shipped defaults. */
export function scoringValuesOf(rules: GameRules | null | undefined): ScoringValues {
  if (rules === null || rules === undefined) {
    return DEFAULT_SCORING_VALUES;
  }
  const scoring = rules.scoring;
  const overtime = rules.overtime;
  if (scoring === null || scoring === undefined || overtime?.tiebreak_try === undefined) {
    return DEFAULT_SCORING_VALUES;
  }
  const value = (candidate: unknown, fallback: number): number =>
    typeof candidate === "number" && Number.isFinite(candidate) ? candidate : fallback;
  return {
    [WIRE.touchdown]: value(scoring.touchdown, 6),
    [WIRE.pat1]: value(scoring.try?.["5"], 1),
    [WIRE.pat2]: value(scoring.try?.["10"], 2),
    [WIRE.overtime]: value(overtime.tiebreak_try.points, 1),
    [WIRE.safety1]: value(scoring.try_safety, 1),
    [WIRE.safety2]: value(scoring.safety, 2),
  };
}
