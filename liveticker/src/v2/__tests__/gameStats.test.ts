import { describe, expect, it } from "vitest";

import { gameStats } from "../gameStats";
import type { Side, Tick } from "../types";

function tickOf(type: string, team: Side): Tick {
  return { text: type, type, team, time: "00:00" };
}

describe("gameStats", () => {
  it("counts first downs, penalties, turnovers and timeouts per side", () => {
    const ticks = [
      tickOf("first_down", "home"),
      tickOf("penalty", "away"),
      tickOf("turnover", "home"),
      tickOf("timeout", "home"),
      tickOf("touchdown", "home"), // not counted
    ];
    expect(gameStats({ ticks })).toEqual({
      home: { firstDowns: 1, penalties: 0, turnovers: 1, timeouts: 1 },
      away: { firstDowns: 0, penalties: 1, turnovers: 0, timeouts: 0 },
    });
  });

  it("returns all-zero counters for a game with no relevant ticks", () => {
    expect(gameStats({ ticks: [] })).toEqual({
      home: { firstDowns: 0, penalties: 0, turnovers: 0, timeouts: 0 },
      away: { firstDowns: 0, penalties: 0, turnovers: 0, timeouts: 0 },
    });
  });

  it("excludes ticks with no team attributed", () => {
    const ticks = [tickOf("first_down", null), tickOf("penalty", null)];
    expect(gameStats({ ticks })).toEqual({
      home: { firstDowns: 0, penalties: 0, turnovers: 0, timeouts: 0 },
      away: { firstDowns: 0, penalties: 0, turnovers: 0, timeouts: 0 },
    });
  });
});
