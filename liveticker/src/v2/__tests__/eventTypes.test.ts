import { describe, expect, it } from "vitest";

import {
  BACKEND_TYPES,
  EVENT_META,
  eventDetail,
  eventIcon,
  eventMeta,
  type BackendType,
} from "../eventTypes";
import {
  ArrowRight,
  Clock,
  Flag,
  Football,
  Interception,
  Play,
  PlusCircle,
  Shield,
  Stopwatch,
  Whistle,
  type IconProps,
} from "../icons";
import type { ComponentType } from "react";

describe("eventTypes", () => {
  it("maps every backend type to a code and a German label", () => {
    for (const type of BACKEND_TYPES) {
      const meta = EVENT_META[type];
      expect(meta.code.length).toBeGreaterThan(0);
      if (type !== "other") {
        expect(meta.label).toBeTruthy();
      }
    }
  });

  it("lists exactly the types the backend can send", () => {
    expect([...BACKEND_TYPES].sort()).toEqual(
      [
        "touchdown",
        "extra_point",
        "overtime_score",
        "safety",
        "turnover",
        "interception",
        "first_down",
        "penalty",
        "clock",
        "timeout",
        "pass",
        "pass_incomplete",
        "run",
        "sack",
        "challenge",
        "field_position",
        "period_start",
        "period_half",
        "period_overtime",
        "period_end",
        "other",
      ].sort(),
    );
  });

  it("falls back to the neutral code for an unknown type", () => {
    expect(eventMeta("something-new")).toEqual({ code: "•", label: null });
  });

  it("extracts the detail with the player and the down/position", () => {
    expect(eventDetail("Run: #11 - 12 Yards · Tackle #4")).toBe(
      "#11 - 12 Yards · Tackle #4",
    );
    expect(eventDetail("First Down - 12 Yards · 2nd & M · A17")).toBe(
      "12 Yards · 2nd & M · A17",
    );
    expect(
      eventDetail("1-Extra-Punkt: #11 - nicht verwandelt · Tackle #4"),
    ).toBe("#11 - nicht verwandelt · Tackle #4");
    expect(eventDetail("Challenge - Passspiel geprüft")).toBe(
      "Passspiel geprüft",
    );
  });

  it("keeps the surname next to the jersey in the detail", () => {
    expect(eventDetail("Touchdown: #7 Müller")).toBe("#7 Müller");
    expect(eventDetail("1-Extra-Punkt: #7 Schmidt - nicht verwandelt")).toBe(
      "#7 Schmidt - nicht verwandelt",
    );
  });

  it("keeps a clock as the detail and never splits inside it", () => {
    expect(eventDetail("Auszeit - 11:30")).toBe("11:30");
    expect(eventDetail("Spielzeit - 05:00")).toBe("05:00");
    expect(eventDetail("Auszeit - 11:30 · Heim")).toBe("11:30 · Heim");
    expect(eventDetail("11:30")).toBe("");
    expect(eventDetail("05:00")).toBe("");
  });

  it("has no detail when the payload only carries the label", () => {
    expect(eventDetail("First Down")).toBe("");
    expect(eventDetail("Spiel gestartet")).toBe("");
  });

  it("uses the expected codes for the core events", () => {
    expect(eventMeta("touchdown").code).toBe("TD");
    expect(eventMeta("extra_point").code).toBe("XP");
    expect(eventMeta("run").code).toBe("LA");
    expect(eventMeta("pass").code).toBe("PA");
    expect(eventMeta("safety").code).toBe("SF");
    expect(eventMeta("interception").code).toBe("IN");
    expect(eventMeta("penalty").code).toBe("ST");
    expect(eventMeta("timeout").code).toBe("AZ");
    expect(eventMeta("period_half").code).toBe("HZ");
    expect(eventMeta("period_start").code).toBe("AN");
  });

  it("maps touchdown to the Football icon", () => {
    expect(eventIcon("touchdown")).toBe(Football);
  });

  it("falls back to Whistle for an unknown type", () => {
    expect(eventIcon("not_a_real_type")).toBe(Whistle);
  });

  it("maps every backend type to exactly the icon the plan's table names", () => {
    const expected: Record<BackendType, ComponentType<IconProps>> = {
      touchdown: Football,
      extra_point: PlusCircle,
      overtime_score: PlusCircle,
      safety: Shield,
      turnover: Whistle,
      interception: Interception,
      first_down: ArrowRight,
      penalty: Flag,
      clock: Stopwatch,
      timeout: Clock,
      pass: Play,
      pass_incomplete: Play,
      run: Play,
      sack: Play,
      challenge: Whistle,
      field_position: Play,
      period_start: Whistle,
      period_half: Whistle,
      period_overtime: Whistle,
      period_end: Whistle,
      other: Whistle,
    };
    for (const type of BACKEND_TYPES) {
      expect(eventIcon(type)).toBe(expected[type]);
    }
  });
});
