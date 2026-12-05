// Phase 8, V3a (#2730): pins what scorecard_v2 sends and previews for every event name
// before the app switches from name literals to the generated vocabulary.
// Every expectation here must hold unchanged after the switch: the wire names
// are stored data, the labels are what officials read.
import { describe, expect, it } from "vitest";

import {
  EXCLUDED_EVENTS,
  MARKER_EVENTS,
  displayOf,
  envelopesForWrite,
  eventOfRow,
  type EventEnvelope,
} from "../../session/events";
import { LOG, NAMES, row } from "./fixtures";

describe("the envelopes", () => {
  it("pins the envelope of every submitted name", () => {
    expect(
      Object.fromEntries(
        NAMES.map((name) => [
          name,
          envelopesForWrite(
            {
              gameId: 1,
              team: "Ravens",
              half: 1,
              event: [{ name, player: 9, input: "Text" }],
            },
            LOG,
          ),
        ]),
      ),
    ).toMatchInlineSnapshot(`
      {
        "1-Extra-Punkt": [
          {
            "code": "pat1",
            "payload": {
              "input": "Text",
            },
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "score",
          },
        ],
        "2-Extra-Punkte": [
          {
            "code": "pat2",
            "payload": {
              "input": "Text",
            },
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "score",
          },
        ],
        "2. Halbzeit gestartet": [
          {
            "code": "2. Halbzeit gestartet",
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "score",
          },
        ],
        "Auszeit": [
          {
            "code": "home",
            "payload": {
              "input": "Text",
            },
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "timeout",
          },
        ],
        "Challenge": [
          {
            "code": "",
            "payload": {
              "input": "Text",
            },
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "challenge",
          },
        ],
        "Feldposition": [
          {
            "code": "",
            "payload": {
              "input": "Text",
            },
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "fieldpos",
          },
        ],
        "First Down": [
          {
            "code": "first_down",
            "payload": {
              "input": "Text",
            },
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "series",
          },
        ],
        "Interception": [
          {
            "code": "interception",
            "payload": {
              "input": "Text",
            },
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "possession",
          },
        ],
        "Overtime": [
          {
            "code": "overtime",
            "payload": {
              "input": "Text",
            },
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "score",
          },
        ],
        "Overtime starten": [
          {
            "code": "overtime",
            "payload": {
              "input": "Text",
            },
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "period",
          },
        ],
        "Overtime startet": [
          {
            "code": "Overtime startet",
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "score",
          },
        ],
        "Pass": [
          {
            "code": "pass",
            "payload": {
              "input": "Text",
            },
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "play",
          },
        ],
        "Pass unvollständig": [
          {
            "code": "pass",
            "payload": {
              "input": "Text",
            },
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "play",
          },
        ],
        "Run": [
          {
            "code": "run",
            "payload": {
              "input": "Text",
            },
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "play",
          },
        ],
        "Sack": [
          {
            "code": "sack",
            "payload": {
              "input": "Text",
            },
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "play",
          },
        ],
        "Safety": [
          {
            "code": "Safety",
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "score",
          },
        ],
        "Safety (+1)": [
          {
            "code": "safety",
            "payload": {
              "input": "Text",
              "points": 1,
            },
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "score",
          },
        ],
        "Safety (+2)": [
          {
            "code": "safety",
            "payload": {
              "input": "Text",
              "points": 2,
            },
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "score",
          },
        ],
        "Spiel beendet": [
          {
            "code": "Spiel beendet",
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "score",
          },
        ],
        "Spiel gestartet": [
          {
            "code": "Spiel gestartet",
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "score",
          },
        ],
        "Spielzeit": [
          {
            "code": "clock",
            "payload": {
              "input": "Text",
            },
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "time",
          },
        ],
        "Strafe": [
          {
            "code": "Text",
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "penalty",
          },
        ],
        "Touchdown": [
          {
            "code": "touchdown",
            "payload": {
              "input": "Text",
            },
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "score",
          },
        ],
        "Turnover": [
          {
            "code": "turnover",
            "payload": {
              "input": "Text",
            },
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "possession",
          },
        ],
        "Unbekannt": [
          {
            "code": "Unbekannt",
            "period": 1,
            "player": 9,
            "side": "home",
            "type": "score",
          },
        ],
      }
    `);
  });

  it("pins what every envelope shows", () => {
    const envelopes: EventEnvelope[] = [
      { type: "score", code: "touchdown" },
      { type: "score", code: "pat1" },
      { type: "score", code: "pat2" },
      { type: "score", code: "pat2", payload: { missed: true } },
      { type: "score", code: "overtime" },
      { type: "score", code: "safety", payload: { points: 1 } },
      { type: "score", code: "safety", payload: { points: 2 } },
      { type: "score", code: "safety", payload: { points: 3 } },
      { type: "score", code: "other" },
      { type: "penalty", code: "x" },
      { type: "challenge" },
      { type: "fieldpos" },
      { type: "series", code: "first_down" },
      { type: "series", code: "other" },
      { type: "possession", code: "turnover" },
      { type: "possession", code: "interception" },
      { type: "possession", code: "home" },
      { type: "time", code: "clock" },
      { type: "timeout", code: "home" },
      { type: "play", code: "pass" },
      { type: "play", code: "pass", payload: { complete: false } },
      { type: "play", code: "run" },
      { type: "play", code: "sack" },
      { type: "play", code: "other" },
      { type: "period", code: "start" },
      { type: "period", code: "half_time" },
      { type: "period", code: "overtime" },
      { type: "period", code: "end" },
      { type: "period", code: "other" },
      { type: "correction", code: "undo" },
    ];
    expect(
      envelopes.map((envelope) => [
        `${envelope.type}/${envelope.code ?? ""}`,
        displayOf(envelope),
      ]),
    ).toMatchInlineSnapshot(`
      [
        [
          "score/touchdown",
          {
            "cop": false,
            "event": "Touchdown",
            "excluded": false,
            "marker": false,
            "value": 6,
          },
        ],
        [
          "score/pat1",
          {
            "cop": false,
            "event": "1-Extra-Punkt",
            "excluded": false,
            "marker": false,
            "value": 1,
          },
        ],
        [
          "score/pat2",
          {
            "cop": false,
            "event": "2-Extra-Punkte",
            "excluded": false,
            "marker": false,
            "value": 2,
          },
        ],
        [
          "score/pat2",
          {
            "cop": false,
            "event": "2-Extra-Punkte",
            "excluded": false,
            "marker": false,
            "value": 0,
          },
        ],
        [
          "score/overtime",
          {
            "cop": false,
            "event": "Overtime",
            "excluded": false,
            "marker": false,
            "value": 1,
          },
        ],
        [
          "score/safety",
          {
            "cop": false,
            "event": "Safety (+1)",
            "excluded": false,
            "marker": false,
            "value": 1,
          },
        ],
        [
          "score/safety",
          {
            "cop": false,
            "event": "Safety (+2)",
            "excluded": false,
            "marker": false,
            "value": 2,
          },
        ],
        [
          "score/safety",
          {
            "cop": false,
            "event": null,
            "excluded": false,
            "marker": false,
            "value": 0,
          },
        ],
        [
          "score/other",
          {
            "cop": false,
            "event": null,
            "excluded": false,
            "marker": false,
            "value": 0,
          },
        ],
        [
          "penalty/x",
          {
            "cop": false,
            "event": "Strafe",
            "excluded": true,
            "marker": false,
            "value": 0,
          },
        ],
        [
          "challenge/",
          {
            "cop": false,
            "event": "Challenge",
            "excluded": false,
            "marker": false,
            "value": 0,
          },
        ],
        [
          "fieldpos/",
          {
            "cop": false,
            "event": "Feldposition",
            "excluded": false,
            "marker": false,
            "value": 0,
          },
        ],
        [
          "series/first_down",
          {
            "cop": false,
            "event": "First Down",
            "excluded": true,
            "marker": false,
            "value": 0,
          },
        ],
        [
          "series/other",
          {
            "cop": false,
            "event": null,
            "excluded": false,
            "marker": false,
            "value": 0,
          },
        ],
        [
          "possession/turnover",
          {
            "cop": true,
            "event": "Turnover",
            "excluded": false,
            "marker": false,
            "value": 0,
          },
        ],
        [
          "possession/interception",
          {
            "cop": true,
            "event": "Interception",
            "excluded": false,
            "marker": false,
            "value": 0,
          },
        ],
        [
          "possession/home",
          {
            "cop": false,
            "event": null,
            "excluded": false,
            "marker": false,
            "value": 0,
          },
        ],
        [
          "time/clock",
          {
            "cop": false,
            "event": "Spielzeit",
            "excluded": true,
            "marker": false,
            "value": 0,
          },
        ],
        [
          "timeout/home",
          {
            "cop": false,
            "event": "Auszeit",
            "excluded": true,
            "marker": false,
            "value": 0,
          },
        ],
        [
          "play/pass",
          {
            "cop": false,
            "event": "Pass",
            "excluded": false,
            "marker": false,
            "value": 0,
          },
        ],
        [
          "play/pass",
          {
            "cop": false,
            "event": "Pass unvollständig",
            "excluded": false,
            "marker": false,
            "value": 0,
          },
        ],
        [
          "play/run",
          {
            "cop": false,
            "event": "Run",
            "excluded": false,
            "marker": false,
            "value": 0,
          },
        ],
        [
          "play/sack",
          {
            "cop": false,
            "event": "Sack",
            "excluded": false,
            "marker": false,
            "value": 0,
          },
        ],
        [
          "play/other",
          {
            "cop": false,
            "event": null,
            "excluded": false,
            "marker": false,
            "value": 0,
          },
        ],
        [
          "period/start",
          {
            "cop": false,
            "event": "Spiel gestartet",
            "excluded": true,
            "marker": true,
            "value": 0,
          },
        ],
        [
          "period/half_time",
          {
            "cop": false,
            "event": "2. Halbzeit gestartet",
            "excluded": true,
            "marker": true,
            "value": 0,
          },
        ],
        [
          "period/overtime",
          {
            "cop": false,
            "event": "Overtime startet",
            "excluded": true,
            "marker": true,
            "value": 0,
          },
        ],
        [
          "period/end",
          {
            "cop": false,
            "event": "Spiel beendet",
            "excluded": true,
            "marker": true,
            "value": 0,
          },
        ],
        [
          "period/other",
          {
            "cop": false,
            "event": null,
            "excluded": false,
            "marker": false,
            "value": 0,
          },
        ],
        [
          "correction/undo",
          {
            "cop": false,
            "event": null,
            "excluded": false,
            "marker": false,
            "value": 0,
          },
        ],
      ]
    `);
  });

  it("pins the excluded and the marker names", () => {
    expect({
      excluded: [...EXCLUDED_EVENTS],
      markers: [...MARKER_EVENTS],
    }).toMatchInlineSnapshot(`
      {
        "excluded": [
          "Strafe",
          "Spielzeit",
          "Auszeit",
          "First Down",
        ],
        "markers": [
          "Spiel gestartet",
          "2. Halbzeit gestartet",
          "Spiel beendet",
        ],
      }
    `);
  });

  it("re-sends a row under its own name", () => {
    expect(eventOfRow(row("Interception")).name).toBe("Interception");
  });
});
