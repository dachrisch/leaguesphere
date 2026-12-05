// Phase 8, V3a (#2730): every row name the app writes is a wire name, never a
// label. Today each event's label equals its wire, so no other test can tell
// `WIRE.x` from `LABEL.x`; this one gives every label its own text and checks
// what the write builders send.
import { EVENTS as REAL_EVENTS } from "ls-client";
import { describe, expect, it, vi } from "vitest";

vi.mock("ls-client", async (importOriginal) => {
  const real = await importOriginal<typeof import("ls-client")>();
  const events = Object.fromEntries(
    Object.entries(real.EVENTS).map(([code, event]) => [
      code,
      { wire: event.wire, label: `label:${event.label}` },
    ]),
  );
  return { ...real, EVENTS: events };
});

import type { GameLogEventInput } from "../../api/types";
import { DEFAULT_SCORING_VALUES } from "../../app/scoring";
import { LABEL, START_OVERTIME, WIRE } from "../../app/vocabulary";
import { challengeEvent } from "../../components/sheets/ChallengeSheet";
import { fieldPositionEvent } from "../../components/sheets/FieldPositionSheet";
import { missedPatEvent } from "../../components/sheets/MissedPatSheet";
import { moreEvent } from "../../components/sheets/MoreSheet";
import {
  interceptionEvent,
  seriesEvent,
  timeEvent,
} from "../../components/sheets/SeriesSheet";
import { touchdownEvents } from "../../components/sheets/TouchdownSheet";
import { penaltyEvent } from "../../components/sheets/penalty/catalogue";
import { playEvents } from "../../components/sheets/play/events";
import { ONE_TAP_EVENT } from "../../screens/tracking-flow/logic";

const WIRES = new Set<string>([
  ...Object.values(REAL_EVENTS).map((event) => event.wire),
  START_OVERTIME,
]);

function names(events: GameLogEventInput[]): string[] {
  return events.map((event) => event.name);
}

describe("labels that differ from their wires", () => {
  it("are what the app shows", () => {
    expect(LABEL.penalty).toBe("label:Strafe");
    expect(WIRE.penalty).toBe("Strafe");
  });

  it("never reach a row name the app writes", () => {
    const written = [
      ...names([challengeEvent(""), challengeEvent("Spot")]),
      ...names([fieldPositionEvent("A", 10)]),
      ...names([missedPatEvent({ points: 1 }), missedPatEvent({ points: 2 })]),
      ...names([moreEvent("overtime", null, 1), moreEvent("safety", null, 1)]),
      ...names([moreEvent("safety", null, 2)]),
      ...names([
        seriesEvent("first", 7),
        seriesEvent("turnover", null),
        seriesEvent("interception", 7),
        timeEvent("time", "10", "00"),
        timeEvent("timeout", "10", "00"),
        interceptionEvent(7, 20, 5),
      ]),
      ...names(touchdownEvents(7)),
      ...names([penaltyEvent("Holding", 7, -5, "repeat")]),
      ...(["pass", "run", "sack"] as const).flatMap((type) =>
        [true, false].flatMap((complete) =>
          names(
            playEvents({
              type,
              complete,
              yards: 5,
              qb: null,
              player: 7,
              defender: 9,
              touchdown: true,
            }),
          ),
        ),
      ),
      ...names(
        playEvents({
          type: "pass",
          complete: false,
          yards: 0,
          qb: null,
          player: null,
          defender: 9,
          interception: { deadBall: 20, returnYards: 5, pickSix: true },
        }),
      ),
      ...names(
        playEvents({
          type: "sack",
          complete: false,
          yards: 3,
          qb: null,
          player: 7,
          safety: true,
        }),
      ),
      ...Object.values(ONE_TAP_EVENT),
      ...Object.keys(DEFAULT_SCORING_VALUES),
    ];
    expect(written.filter((name) => !WIRES.has(name))).toEqual([]);
  });
});
