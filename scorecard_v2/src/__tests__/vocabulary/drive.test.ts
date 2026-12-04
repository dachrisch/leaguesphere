// Phase 8, V3a (#2730): pins what the series engine (`app/drive.ts`) and the
// timeout budget (`app/timeouts.ts`) do with every event name before the app
// switches from name literals to the generated vocabulary. Every expectation
// here must hold unchanged after the switch.
import { describe, expect, it } from "vitest";

import { type DriveState, driveAfter } from "../../app/drive";
import { timeoutBudget } from "../../app/timeouts";
import { NAMES, row } from "./fixtures";

/** Names an exact match must not mistake for a vocabulary name. */
const VARIANTS = ["touchdown", "Touchdown ", "pass unvollständig"] as const;

function text(state: DriveState): string {
  const phase = state.phase === "try" ? "try" : `${state.down}&${state.toGo}`;
  return `${phase} @${state.ballOn ?? "-"}${state.goal ? " goal" : ""}`;
}

/** Rows are newest first, as the log hands them to `driveAfter`. */
const RUN_12 = row("Run", { key: "run12", payload: { yards: 12 } });
const RUN_3 = row("Run", { key: "run3", payload: { yards: 3 } });

describe("the series engine", () => {
  it("pins the series after a 12-yard run, the name, and a 3-yard run", () => {
    expect(
      Object.fromEntries(
        [...NAMES, ...VARIANTS].map((name) => {
          const named = row(name, { key: "named" });
          return [
            name,
            [
              text(driveAfter([named, RUN_12])),
              text(driveAfter([RUN_3, named, RUN_12])),
            ].join(" | "),
          ];
        }),
      ),
    ).toMatchInlineSnapshot(`
      {
        "1-Extra-Punkt": "1&20 @5 | 2&17 @8",
        "2-Extra-Punkte": "1&20 @5 | 2&17 @8",
        "2. Halbzeit gestartet": "1&20 @5 | 2&17 @8",
        "Auszeit": "2&8 @17 | 3&5 @20",
        "Challenge": "2&8 @17 | 3&5 @20",
        "Feldposition": "2&8 @17 | 3&5 @20",
        "First Down": "1&8 @17 | 2&5 @20",
        "Interception": "1&20 @5 | 2&17 @8",
        "Overtime": "2&8 @17 | 3&5 @20",
        "Overtime starten": "2&8 @17 | 3&5 @20",
        "Overtime startet": "1&25 @25 goal | 2&22 @28 goal",
        "Pass": "3&8 @17 | 4&5 @20",
        "Pass unvollständig": "3&8 @17 | 4&5 @20",
        "Run": "3&8 @17 | 4&5 @20",
        "Sack": "3&8 @17 | 4&5 @20",
        "Safety": "1&20 @5 | 2&17 @8",
        "Safety (+1)": "1&20 @5 | 2&17 @8",
        "Safety (+2)": "1&20 @5 | 2&17 @8",
        "Spiel beendet": "1&20 @5 | 2&17 @8",
        "Spiel gestartet": "1&20 @5 | 2&17 @8",
        "Spielzeit": "2&8 @17 | 3&5 @20",
        "Strafe": "2&8 @17 | 3&5 @20",
        "Touchdown": "try @45 goal | 2&2 @48 goal",
        "Touchdown ": "2&8 @17 | 3&5 @20",
        "Turnover": "1&20 @5 | 2&17 @8",
        "Unbekannt": "2&8 @17 | 3&5 @20",
        "pass unvollständig": "2&8 @17 | 3&5 @20",
        "touchdown": "2&8 @17 | 3&5 @20",
      }
    `);
  });
});

describe("the timeout budget", () => {
  it("pins which names count as a charged timeout", () => {
    expect(
      Object.fromEntries(
        [...NAMES, ...VARIANTS].map((name) => [
          name,
          timeoutBudget([row(name)], "Ravens", 1, 3).used,
        ]),
      ),
    ).toMatchInlineSnapshot(`
      {
        "1-Extra-Punkt": 0,
        "2-Extra-Punkte": 0,
        "2. Halbzeit gestartet": 0,
        "Auszeit": 1,
        "Challenge": 0,
        "Feldposition": 0,
        "First Down": 0,
        "Interception": 0,
        "Overtime": 0,
        "Overtime starten": 0,
        "Overtime startet": 0,
        "Pass": 0,
        "Pass unvollständig": 0,
        "Run": 0,
        "Sack": 0,
        "Safety": 0,
        "Safety (+1)": 0,
        "Safety (+2)": 0,
        "Spiel beendet": 0,
        "Spiel gestartet": 0,
        "Spielzeit": 0,
        "Strafe": 0,
        "Touchdown": 0,
        "Touchdown ": 0,
        "Turnover": 0,
        "Unbekannt": 0,
        "pass unvollständig": 0,
        "touchdown": 0,
      }
    `);
  });
});
