// Phase 8, V3a (#2730): pins what scorecard_v2 renders and decides in the log for every event name
// before the app switches from name literals to the generated vocabulary.
// Every expectation here must hold unchanged after the switch: the wire names
// are stored data, the labels are what officials read.
import { EVENTS } from "ls-client";
import { describe, expect, it } from "vitest";

import {
  describeRow,
  isEditable,
  isMarker,
  isMissedTry,
  isScoring,
  isUndoable,
  undoBody,
} from "../../components/EventLog";
import { NAMES, row } from "./fixtures";

describe("the generated vocabulary carries today's bytes", () => {
  it("pins every code's wire name and label", () => {
    expect(
      Object.fromEntries(
        Object.entries(EVENTS).map(([code, entry]) => [
          code,
          `${entry.wire} | ${entry.label}`,
        ]),
      ),
    ).toMatchInlineSnapshot(`
      {
        "challenge": "Challenge | Challenge",
        "clock": "Spielzeit | Spielzeit",
        "field_position": "Feldposition | Feldposition",
        "first_down": "First Down | First Down",
        "interception": "Interception | Interception",
        "overtime": "Overtime | Overtime",
        "pass": "Pass | Pass",
        "pass_incomplete": "Pass unvollständig | Pass unvollständig",
        "pat1": "1-Extra-Punkt | 1-Extra-Punkt",
        "pat2": "2-Extra-Punkte | 2-Extra-Punkte",
        "penalty": "Strafe | Strafe",
        "period_end": "Spiel beendet | Spiel beendet",
        "period_half": "2. Halbzeit gestartet | 2. Halbzeit gestartet",
        "period_overtime": "Overtime startet | Overtime startet",
        "period_start": "Spiel gestartet | Spiel gestartet",
        "run": "Run | Run",
        "sack": "Sack | Sack",
        "safety1": "Safety (+1) | Safety (+1)",
        "safety2": "Safety (+2) | Safety (+2)",
        "timeout": "Auszeit | Auszeit",
        "touchdown": "Touchdown | Touchdown",
        "turnover": "Turnover | Turnover",
      }
    `);
  });
});

describe("the log rows", () => {
  it("pins the label, the detail and the kind of every name", () => {
    expect(
      Object.fromEntries(NAMES.map((name) => [name, describeRow(row(name))])),
    ).toMatchInlineSnapshot(`
      {
        "1-Extra-Punkt": {
          "kind": "pat",
          "primary": "1 Extrapunkt Ravens",
          "secondary": "#12",
        },
        "2-Extra-Punkte": {
          "kind": "pat",
          "primary": "2 Extrapunkte Ravens",
          "secondary": "#12",
        },
        "2. Halbzeit gestartet": {
          "kind": "note",
          "primary": "2. Halbzeit gestartet",
          "secondary": "Detail",
        },
        "Auszeit": {
          "kind": "to",
          "primary": "Auszeit Ravens",
          "secondary": "Detail",
        },
        "Challenge": {
          "kind": "note",
          "primary": "Challenge",
          "secondary": "Detail",
        },
        "Feldposition": {
          "kind": "note",
          "primary": "Feldposition",
          "secondary": "Detail",
        },
        "First Down": {
          "kind": "first",
          "primary": "1st Down Ravens",
          "secondary": "#12 · Detail",
        },
        "Interception": {
          "kind": "int",
          "primary": "Interception Ravens",
          "secondary": "#12 · Detail",
        },
        "Overtime": {
          "kind": "pat",
          "primary": "Overtime Ravens",
          "secondary": "#12",
        },
        "Overtime starten": {
          "kind": "note",
          "primary": "Overtime starten",
          "secondary": "Detail",
        },
        "Overtime startet": {
          "kind": "note",
          "primary": "Overtime startet",
          "secondary": "Detail",
        },
        "Pass": {
          "kind": "play",
          "primary": "Pass Ravens",
          "secondary": "#12 · Detail",
        },
        "Pass unvollständig": {
          "kind": "play",
          "primary": "Pass unvollständig Ravens",
          "secondary": "#12 · Detail",
        },
        "Run": {
          "kind": "play",
          "primary": "Run Ravens",
          "secondary": "#12 · Detail",
        },
        "Sack": {
          "kind": "play",
          "primary": "Sack Ravens",
          "secondary": "#12 · Detail",
        },
        "Safety": {
          "kind": "safety",
          "primary": "Safety · Ravens",
          "secondary": "#12",
        },
        "Safety (+1)": {
          "kind": "safety",
          "primary": "Safety · Ravens",
          "secondary": "+1 Punkt · #12",
        },
        "Safety (+2)": {
          "kind": "safety",
          "primary": "Safety · Ravens",
          "secondary": "+2 Punkte · #12",
        },
        "Spiel beendet": {
          "kind": "note",
          "primary": "Spiel beendet",
          "secondary": "Detail",
        },
        "Spiel gestartet": {
          "kind": "note",
          "primary": "Spiel gestartet",
          "secondary": "Detail",
        },
        "Spielzeit": {
          "kind": "time",
          "primary": "Spielzeit Detail",
          "secondary": null,
        },
        "Strafe": {
          "kind": "pen",
          "primary": "Strafe gegen Ravens",
          "secondary": "Detail · #12",
        },
        "Touchdown": {
          "kind": "td",
          "primary": "Touchdown Ravens",
          "secondary": "#12 · Detail",
        },
        "Turnover": {
          "kind": "int",
          "primary": "Turnover Ravens",
          "secondary": "#12 · Detail",
        },
        "Unbekannt": {
          "kind": "note",
          "primary": "Unbekannt",
          "secondary": "Detail",
        },
      }
    `);
  });

  it("pins a row without team, jersey or detail", () => {
    expect(
      Object.fromEntries(
        NAMES.map((name) => [
          name,
          describeRow(row(name, { team: null, player: null, input: null })),
        ]),
      ),
    ).toMatchInlineSnapshot(`
      {
        "1-Extra-Punkt": {
          "kind": "pat",
          "primary": "1 Extrapunkt –",
          "secondary": null,
        },
        "2-Extra-Punkte": {
          "kind": "pat",
          "primary": "2 Extrapunkte –",
          "secondary": null,
        },
        "2. Halbzeit gestartet": {
          "kind": "note",
          "primary": "2. Halbzeit gestartet",
          "secondary": null,
        },
        "Auszeit": {
          "kind": "to",
          "primary": "Auszeit –",
          "secondary": null,
        },
        "Challenge": {
          "kind": "note",
          "primary": "Challenge",
          "secondary": null,
        },
        "Feldposition": {
          "kind": "note",
          "primary": "Feldposition",
          "secondary": null,
        },
        "First Down": {
          "kind": "first",
          "primary": "1st Down –",
          "secondary": null,
        },
        "Interception": {
          "kind": "int",
          "primary": "Interception –",
          "secondary": null,
        },
        "Overtime": {
          "kind": "pat",
          "primary": "Overtime –",
          "secondary": null,
        },
        "Overtime starten": {
          "kind": "note",
          "primary": "Overtime starten",
          "secondary": null,
        },
        "Overtime startet": {
          "kind": "note",
          "primary": "Overtime startet",
          "secondary": null,
        },
        "Pass": {
          "kind": "play",
          "primary": "Pass –",
          "secondary": null,
        },
        "Pass unvollständig": {
          "kind": "play",
          "primary": "Pass unvollständig –",
          "secondary": null,
        },
        "Run": {
          "kind": "play",
          "primary": "Run –",
          "secondary": null,
        },
        "Sack": {
          "kind": "play",
          "primary": "Sack –",
          "secondary": null,
        },
        "Safety": {
          "kind": "safety",
          "primary": "Safety · –",
          "secondary": null,
        },
        "Safety (+1)": {
          "kind": "safety",
          "primary": "Safety · –",
          "secondary": "+1 Punkt",
        },
        "Safety (+2)": {
          "kind": "safety",
          "primary": "Safety · –",
          "secondary": "+2 Punkte",
        },
        "Spiel beendet": {
          "kind": "note",
          "primary": "Spiel beendet",
          "secondary": null,
        },
        "Spiel gestartet": {
          "kind": "note",
          "primary": "Spiel gestartet",
          "secondary": null,
        },
        "Spielzeit": {
          "kind": "time",
          "primary": "Spielzeit",
          "secondary": null,
        },
        "Strafe": {
          "kind": "pen",
          "primary": "Strafe gegen –",
          "secondary": null,
        },
        "Touchdown": {
          "kind": "td",
          "primary": "Touchdown –",
          "secondary": null,
        },
        "Turnover": {
          "kind": "int",
          "primary": "Turnover –",
          "secondary": null,
        },
        "Unbekannt": {
          "kind": "note",
          "primary": "Unbekannt",
          "secondary": null,
        },
      }
    `);
  });

  it("pins the missed tries and the unsportsmanlike penalty", () => {
    expect({
      pat1: describeRow(row("1-Extra-Punkt", { payload: { missed: true } })),
      pat2: describeRow(
        row("2-Extra-Punkte", { input: "nicht verwandelt · Tackle #2" }),
      ),
      pat2Bare: describeRow(row("2-Extra-Punkte", { input: "nicht verwandelt" })),
      penalty: describeRow(
        row("Strafe", { payload: { unsportsmanlike: " 4, 7 " } }),
      ),
      touchdownMissed: isMissedTry(row("Touchdown", { payload: { missed: true } })),
    }).toMatchInlineSnapshot(`
      {
        "pat1": {
          "kind": "pat",
          "missed": true,
          "primary": "1 Extrapunkt nicht verwandelt Ravens",
          "secondary": "#12 · Detail",
        },
        "pat2": {
          "kind": "pat",
          "missed": true,
          "primary": "2 Extrapunkte nicht verwandelt Ravens",
          "secondary": "#12 · Tackle #2",
        },
        "pat2Bare": {
          "kind": "pat",
          "missed": true,
          "primary": "2 Extrapunkte nicht verwandelt Ravens",
          "secondary": "#12",
        },
        "penalty": {
          "kind": "pen",
          "primary": "Strafe gegen Ravens",
          "secondary": "Detail · Nr. 4, 7 · #12",
        },
        "touchdownMissed": false,
      }
    `);
  });

  it("pins marker, undo, edit and scoring per name", () => {
    expect(
      Object.fromEntries(
        NAMES.map((name) => {
          const flags = [
            isMarker(row(name)) ? "marker" : "-",
            isUndoable(row(name)) ? "undoable" : "-",
            isEditable(row(name)) ? "editable" : "-",
            isScoring(row(name)) ? "scoring" : "-",
            isMissedTry(row(name, { input: "nicht verwandelt" })) ? "missed" : "-",
          ];
          return [name, flags.join(" ")];
        }),
      ),
    ).toMatchInlineSnapshot(`
      {
        "1-Extra-Punkt": "- undoable editable scoring missed",
        "2-Extra-Punkte": "- undoable editable scoring missed",
        "2. Halbzeit gestartet": "marker undoable - - -",
        "Auszeit": "- undoable editable - -",
        "Challenge": "- undoable editable - -",
        "Feldposition": "- undoable editable - -",
        "First Down": "- undoable editable - -",
        "Interception": "- undoable editable - -",
        "Overtime": "- undoable editable scoring -",
        "Overtime starten": "- undoable - - -",
        "Overtime startet": "marker undoable - - -",
        "Pass": "- undoable editable - -",
        "Pass unvollständig": "- undoable editable - -",
        "Run": "- undoable editable - -",
        "Sack": "- undoable editable - -",
        "Safety": "- undoable editable scoring -",
        "Safety (+1)": "- undoable editable scoring -",
        "Safety (+2)": "- undoable editable scoring -",
        "Spiel beendet": "marker - - - -",
        "Spiel gestartet": "marker - - - -",
        "Spielzeit": "- undoable editable - -",
        "Strafe": "- undoable editable - -",
        "Touchdown": "- undoable editable scoring -",
        "Turnover": "- undoable editable - -",
        "Unbekannt": "- undoable - - -",
      }
    `);
  });

  it("pins the undo body of a row no event wrote", () => {
    expect(
      Object.fromEntries(
        NAMES.map((name) => [
          name,
          undoBody(row(name, { eventSeq: null })),
        ]),
      ),
    ).toMatchInlineSnapshot(`
      {
        "1-Extra-Punkt": {
          "sequence": 2,
        },
        "2-Extra-Punkte": {
          "sequence": 2,
        },
        "2. Halbzeit gestartet": {
          "sequence": 2,
        },
        "Auszeit": {
          "team_log_id": 7,
        },
        "Challenge": {
          "sequence": 2,
        },
        "Feldposition": {
          "sequence": 2,
        },
        "First Down": {
          "team_log_id": 7,
        },
        "Interception": {
          "sequence": 2,
        },
        "Overtime": {
          "sequence": 2,
        },
        "Overtime starten": {
          "sequence": 2,
        },
        "Overtime startet": {
          "sequence": 2,
        },
        "Pass": {
          "sequence": 2,
        },
        "Pass unvollständig": {
          "sequence": 2,
        },
        "Run": {
          "sequence": 2,
        },
        "Sack": {
          "sequence": 2,
        },
        "Safety": {
          "sequence": 2,
        },
        "Safety (+1)": {
          "sequence": 2,
        },
        "Safety (+2)": {
          "sequence": 2,
        },
        "Spiel beendet": {
          "sequence": 2,
        },
        "Spiel gestartet": {
          "sequence": 2,
        },
        "Spielzeit": {
          "team_log_id": 7,
        },
        "Strafe": {
          "team_log_id": 7,
        },
        "Touchdown": {
          "sequence": 2,
        },
        "Turnover": {
          "sequence": 2,
        },
        "Unbekannt": {
          "sequence": 2,
        },
      }
    `);
  });
});
