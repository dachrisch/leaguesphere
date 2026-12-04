import { EVENTS, EVENT_CODES, labelOf, wireOf } from "ls-client";
import { describe, expect, it } from "vitest";

import { LABEL, WIRE, codeOf, wiresOf } from "./vocabulary";

describe("the app's view of the generated vocabulary", () => {
  it("names every code with the generated wire and label", () => {
    for (const code of EVENT_CODES) {
      expect(WIRE[code]).toBe(wireOf(code));
      expect(LABEL[code]).toBe(labelOf(code));
    }
    expect(Object.keys(WIRE)).toEqual(Object.keys(EVENTS));
  });

  it("reads a stored wire name back into its code", () => {
    for (const code of EVENT_CODES) {
      expect(codeOf(wireOf(code))).toBe(code);
    }
  });

  it("knows no code for a name outside the vocabulary", () => {
    expect(codeOf("Safety")).toBeNull();
    expect(codeOf("Overtime starten")).toBeNull();
    expect(codeOf("")).toBeNull();
  });

  it("collects the wire names of several codes", () => {
    expect([...wiresOf("pat1", "pat2")]).toEqual([
      wireOf("pat1"),
      wireOf("pat2"),
    ]);
    expect(wiresOf().size).toBe(0);
  });
});
