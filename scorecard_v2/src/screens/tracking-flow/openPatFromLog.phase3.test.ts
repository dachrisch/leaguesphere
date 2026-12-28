import { describe, expect, it } from "vitest";

import type { GameLog, GameLogEvent } from "../../api/types";
import { openPatFromLog } from "./logic";

const team = (name: string) => ({
  id: 1,
  name,
  score: 0,
  firsthalf: { score: 0, entries: [] },
  secondhalf: { score: 0, entries: [] },
});

const event = (over: Partial<GameLogEvent> = {}): GameLogEvent => ({
  id: 1,
  sequence: 3,
  seq: 1,
  team: "Ravens",
  event: "Touchdown",
  player: 7,
  input: null,
  half: 1,
  cop: false,
  isDeleted: false,
  time: "2026-11-26T12:00:00Z",
  ...over,
});

const makeLog = (over: Partial<GameLog> = {}): GameLog => ({
  gameId: 42,
  isFirstHalf: true,
  inPossession: "Ravens",
  events: [],
  home: team("Ravens"),
  away: team("Wolves"),
  ...over,
});

describe("openPatFromLog", () => {
  it("returns nothing unless the drive is in the try phase", () => {
    expect(openPatFromLog(makeLog())).toBeNull();
    expect(
      openPatFromLog(
        makeLog({
          events: [
            event({ id: 2, sequence: 4, event: "1-Extra-Punkt" }),
            event({ id: 1, sequence: 3 }),
          ],
        }),
      ),
    ).toBeNull();
  });

  it("returns nothing without a live touchdown or team", () => {
    expect(
      openPatFromLog(
        makeLog({ inPossession: null, events: [event()] }),
      ),
    ).toEqual({ team: "Ravens", jersey: 7, group: 3 });
    expect(
      openPatFromLog(
        makeLog({ events: [event({ team: null })] }),
      ),
    ).toBeNull();
    expect(
      openPatFromLog(
        makeLog({ inPossession: "Wolves", events: [event()] }),
      ),
    ).toBeNull();
  });

  it("reports the scoring team, jersey and submission group", () => {
    expect(openPatFromLog(makeLog({ events: [event()] }))).toEqual({
      team: "Ravens",
      jersey: 7,
      group: 3,
    });
    expect(
      openPatFromLog(makeLog({ events: [event({ sequence: 0 })] })),
    ).toEqual({
      team: "Ravens",
      jersey: 7,
      group: null,
    });
  });
});
