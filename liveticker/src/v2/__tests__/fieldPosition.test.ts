import { describe, expect, it } from "vitest";

import { parseFieldPosition } from "../fieldPosition";

describe("parseFieldPosition", () => {
  it("parses a mid-field down and distance", () => {
    expect(
      parseFieldPosition("Pass: #3 - 7 Yards · QB #9 · 2nd & M · A12"),
    ).toEqual({
      down: 2,
      goal: false,
      spot: { side: "A", yards: 12 },
    });
  });

  it("parses a goal-to-go spot at midfield", () => {
    expect(parseFieldPosition("Lauf: #7 - 4 Yards · 1st & G · M")).toEqual({
      down: 1,
      goal: true,
      spot: "M",
    });
  });

  it("parses a German decimal-comma yardage", () => {
    expect(
      parseFieldPosition("Sack: #52 - -4 Yards · 3rd & M · B4,5"),
    ).toEqual({
      down: 3,
      goal: false,
      spot: { side: "B", yards: 4.5 },
    });
  });

  it("returns null when there is no down/spot suffix", () => {
    expect(parseFieldPosition("Auszeit")).toBeNull();
    expect(
      parseFieldPosition("Touchdown: #28 - Pass #23 · 14 Yards"),
    ).toBeNull();
  });
});
