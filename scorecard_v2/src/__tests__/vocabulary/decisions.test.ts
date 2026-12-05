// Phase 8, V3a (#2730): pins what scorecard_v2 scores and decides about possession for every event name
// before the app switches from name literals to the generated vocabulary.
// Every expectation here must hold unchanged after the switch: the wire names
// are stored data, the labels are what officials read.
import { describe, expect, it } from "vitest";

import type { GameRules } from "../../api/rules";
import type { GameLogEventInput } from "../../api/types";
import { DEFAULT_SCORING_VALUES, scoringValuesOf } from "../../app/scoring";
import {
  ONE_TAP_EVENT,
  describeSaved,
  flipsPossession,
  writeTeam,
} from "../../screens/tracking-flow/logic";
import {
  undoPossessionTeam,
  undoneTouchdown,
  undoneTry,
} from "../../session/possessionUndo";
import { LOG, NAMES, row } from "./fixtures";

describe("the scoring table", () => {
  it("pins the defaults and the definition's keys", () => {
    const rules = {
      scoring: { touchdown: 6, try: { "5": 1, "10": 2 }, try_safety: 1, safety: 2 },
      overtime: { tiebreak_try: { points: 1 } },
    } as unknown as GameRules;
    expect({
      defaults: DEFAULT_SCORING_VALUES,
      fromRules: scoringValuesOf(rules),
    }).toMatchInlineSnapshot(`
      {
        "defaults": {
          "1-Extra-Punkt": 1,
          "2-Extra-Punkte": 2,
          "Overtime": 1,
          "Safety (+1)": 1,
          "Safety (+2)": 2,
          "Touchdown": 6,
        },
        "fromRules": {
          "1-Extra-Punkt": 1,
          "2-Extra-Punkte": 2,
          "Overtime": 1,
          "Safety (+1)": 1,
          "Safety (+2)": 2,
          "Touchdown": 6,
        },
      }
    `);
  });
});

describe("possession and confirmation", () => {
  it("pins which names hand the ball over and what the toast says", () => {
    expect(
      Object.fromEntries(
        NAMES.map((name) => {
          const events: GameLogEventInput[] = [{ name }];
          return [
            name,
            [
              flipsPossession(events) ? "flips" : "keeps",
              writeTeam(events, "Ravens", "Hawks"),
              describeSaved(events),
              describeSaved([{ name, input: "12:00" }]),
            ].join(" | "),
          ];
        }),
      ),
    ).toMatchInlineSnapshot(`
      {
        "1-Extra-Punkt": "flips | Ravens | Extrapunkt gespeichert | Extrapunkt gespeichert · 12:00",
        "2-Extra-Punkte": "flips | Ravens | 2 Extrapunkte gespeichert | 2 Extrapunkte gespeichert · 12:00",
        "2. Halbzeit gestartet": "flips | Ravens | 2. Halbzeit gestartet gespeichert | 2. Halbzeit gestartet gespeichert · 12:00",
        "Auszeit": "keeps | Ravens | Auszeit gespeichert | Auszeit gespeichert · 12:00",
        "Challenge": "keeps | Ravens | Challenge gespeichert | Challenge gespeichert · 12:00",
        "Feldposition": "keeps | Ravens | Feldposition gespeichert | Feldposition gespeichert · 12:00",
        "First Down": "keeps | Ravens | 1st Down gespeichert | 1st Down gespeichert · 12:00",
        "Interception": "flips | Hawks | Interception gespeichert | Interception gespeichert · 12:00",
        "Overtime": "flips | Ravens | Overtime gespeichert | Overtime gespeichert · 12:00",
        "Overtime starten": "keeps | Ravens | Overtime gestartet | Overtime gestartet · 12:00",
        "Overtime startet": "flips | Ravens | Overtime startet gespeichert | Overtime startet gespeichert · 12:00",
        "Pass": "keeps | Ravens | Pass gespeichert | Pass gespeichert · 12:00",
        "Pass unvollständig": "keeps | Ravens | Pass gespeichert | Pass gespeichert · 12:00",
        "Run": "keeps | Ravens | Run gespeichert | Run gespeichert · 12:00",
        "Sack": "keeps | Ravens | Sack gespeichert | Sack gespeichert · 12:00",
        "Safety": "flips | Ravens | Safety gespeichert | Safety gespeichert · 12:00",
        "Safety (+1)": "flips | Ravens | Safety gespeichert | Safety gespeichert · 12:00",
        "Safety (+2)": "flips | Ravens | Safety gespeichert | Safety gespeichert · 12:00",
        "Spiel beendet": "flips | Ravens | Spiel beendet gespeichert | Spiel beendet gespeichert · 12:00",
        "Spiel gestartet": "flips | Ravens | Spiel gestartet gespeichert | Spiel gestartet gespeichert · 12:00",
        "Spielzeit": "keeps | Ravens | Spielzeit gespeichert | Spielzeit gespeichert · 12:00",
        "Strafe": "keeps | Ravens | Strafe gespeichert | Strafe gespeichert · 12:00",
        "Touchdown": "keeps | Ravens | Touchdown gespeichert | Touchdown gespeichert · 12:00",
        "Turnover": "flips | Ravens | Turnover gespeichert | Turnover gespeichert · 12:00",
        "Unbekannt": "flips | Ravens | Unbekannt gespeichert | Unbekannt gespeichert · 12:00",
      }
    `);
  });

  it("pins the one-tap names", () => {
    expect(ONE_TAP_EVENT).toMatchInlineSnapshot(`
      {
        "first": "First Down",
        "interception": "Interception",
        "turnover": "Turnover",
      }
    `);
  });

  it("pins which team gets the ball back on undo, per name", () => {
    expect(
      Object.fromEntries(
        NAMES.map((name) => [
          name,
          [
            undoPossessionTeam(row(name), LOG),
            undoPossessionTeam(row(name, { payload: { try_defense: true } }), LOG),
          ].join(" / "),
        ]),
      ),
    ).toMatchInlineSnapshot(`
      {
        "1-Extra-Punkt": "Ravens / Hawks",
        "2-Extra-Punkte": "Ravens / Hawks",
        "2. Halbzeit gestartet": " / ",
        "Auszeit": " / ",
        "Challenge": " / ",
        "Feldposition": " / ",
        "First Down": " / ",
        "Interception": "Hawks / Hawks",
        "Overtime": "Ravens / Ravens",
        "Overtime starten": " / ",
        "Overtime startet": " / ",
        "Pass": " / ",
        "Pass unvollständig": " / ",
        "Run": " / ",
        "Sack": " / ",
        "Safety": "Hawks / Hawks",
        "Safety (+1)": "Hawks / Hawks",
        "Safety (+2)": "Hawks / Hawks",
        "Spiel beendet": " / ",
        "Spiel gestartet": " / ",
        "Spielzeit": " / ",
        "Strafe": " / ",
        "Touchdown": " / ",
        "Turnover": "Ravens / Ravens",
        "Unbekannt": " / ",
      }
    `);
  });

  it("pins the touchdown and the try of an undone group", () => {
    const rows = [
      row("Touchdown", { key: "td", groupSequence: 5 }),
      row("2-Extra-Punkte", { key: "pat", groupSequence: 5 }),
      row("First Down", { key: "fd", groupSequence: 6 }),
    ];
    expect({
      touchdown: undoneTouchdown(rows[1], rows)?.key ?? null,
      try: undoneTry(rows[0], rows)?.key ?? null,
      none: undoneTouchdown(rows[2], rows)?.key ?? null,
    }).toMatchInlineSnapshot(`
      {
        "none": null,
        "touchdown": "td",
        "try": "pat",
      }
    `);
  });
});
