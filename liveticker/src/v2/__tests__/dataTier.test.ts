import { describe, expect, it } from "vitest";

import { gameDataTier } from "../dataTier";
import type { Tick } from "../types";

const FULL_TYPES = ["pass", "pass_incomplete", "run", "sack", "field_position"];

function tickOf(type: string): Tick {
  return { text: type, type, team: null, time: "00:00" };
}

describe("gameDataTier", () => {
  it("is result when there are no ticks", () => {
    expect(gameDataTier({ tick_count: 0, ticks: [] })).toBe("result");
  });

  it("is points when ticks exist but none are play-level", () => {
    expect(
      gameDataTier({
        tick_count: 2,
        ticks: [tickOf("touchdown"), tickOf("timeout")],
      }),
    ).toBe("points");
  });

  it.each(FULL_TYPES)("is full when a %s tick is present", (type) => {
    expect(gameDataTier({ tick_count: 1, ticks: [tickOf(type)] })).toBe(
      "full",
    );
  });

  it("is full when a full-type tick is mixed with other ticks", () => {
    expect(
      gameDataTier({
        tick_count: 2,
        ticks: [tickOf("touchdown"), tickOf("run")],
      }),
    ).toBe("full");
  });
});
