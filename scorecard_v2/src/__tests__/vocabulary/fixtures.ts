// Phase 8, V3a (#2730): fixtures of the vocabulary characterization tests.
// Every name a scorecard_v2 row can carry, one game log and one row factory.
import type { GameLog } from "../../api/types";
import type { LogRow } from "../../components/EventLog";

/** Every name a `TeamLog` row of this app can carry, plus the legacy ones. */
export const NAMES = [
  "Touchdown",
  "1-Extra-Punkt",
  "2-Extra-Punkte",
  "Overtime",
  "Safety (+1)",
  "Safety (+2)",
  "Safety",
  "Turnover",
  "Interception",
  "First Down",
  "Strafe",
  "Spielzeit",
  "Auszeit",
  "Spiel gestartet",
  "2. Halbzeit gestartet",
  "Overtime startet",
  "Spiel beendet",
  "Pass",
  "Pass unvollständig",
  "Run",
  "Sack",
  "Challenge",
  "Feldposition",
  "Overtime starten",
  "Unbekannt",
] as const;

export const LOG: GameLog = {
  gameId: 1,
  isFirstHalf: true,
  home: {
    id: 1,
    name: "Ravens",
    score: 0,
    firsthalf: { score: 0, entries: [] },
    secondhalf: { score: 0, entries: [] },
  },
  away: {
    id: 2,
    name: "Hawks",
    score: 0,
    firsthalf: { score: 0, entries: [] },
    secondhalf: { score: 0, entries: [] },
  },
};

export function row(event: string, overrides: Partial<LogRow> = {}): LogRow {
  return {
    key: `k-${event}`,
    teamLogId: 7,
    eventSeq: 3,
    groupSequence: 2,
    team: "Ravens",
    event,
    player: 12,
    input: "Detail",
    half: 1,
    cop: false,
    isDeleted: false,
    time: "2026-12-04T10:00:00Z",
    payload: null,
    ...overrides,
  };
}
