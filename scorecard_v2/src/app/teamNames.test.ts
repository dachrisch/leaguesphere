import { describe, expect, it } from "vitest";

import type { Game, GameLog, GameLogEvent, GameLogTeam } from "../api/types";
import { teamDisplayNames, withTeamDisplayNames } from "./teamNames";

function team(overrides: Partial<GameLogTeam> = {}): GameLogTeam {
  return {
    id: 1,
    name: "Ravens",
    score: 0,
    firsthalf: { score: 0, entries: [] },
    secondhalf: { score: 0, entries: [] },
    ...overrides,
  };
}

function event(overrides: Partial<GameLogEvent> = {}): GameLogEvent {
  return {
    id: 1,
    sequence: 1,
    team: "Ravens",
    event: "Touchdown",
    player: 7,
    input: null,
    half: 1,
    cop: false,
    isDeleted: false,
    time: "2026-12-28T12:00:00+00:00",
    ...overrides,
  };
}

function log(overrides: Partial<GameLog> = {}): GameLog {
  return {
    gameId: 42,
    isFirstHalf: true,
    inPossession: "Ravens",
    events: [event()],
    home: team(),
    away: team({ id: 2, name: "Wolves" }),
    ...overrides,
  };
}

function game(overrides: Partial<Game> = {}): Game {
  return {
    id: 42,
    scheduled: "13:30:00",
    field: 2,
    officials: "Crew",
    officialsId: 7,
    stage: "Vorrunde",
    standing: "",
    home: "The rising bird team from the north",
    away: "Speed and precision football",
    home_display: "Lichtenberg Lions",
    away_display: "Nürnberg Renegades",
    points_home: null,
    points_away: null,
    status: "Geplant",
    id_home: "11",
    id_away: "12",
    ...overrides,
  };
}

describe("teamDisplayNames", () => {
  it("prefers the trimmed fan display names and falls back to the descriptions", () => {
    expect(teamDisplayNames(game())).toEqual({
      home: "Lichtenberg Lions",
      away: "Nürnberg Renegades",
    });
    expect(
      teamDisplayNames(
        game({
          home_display: "  ",
          away_display: undefined,
        }),
      ),
    ).toEqual({
      home: "The rising bird team from the north",
      away: "Speed and precision football",
    });
  });

  it("answers nulls for an unresolved placeholder without descriptions", () => {
    expect(
      teamDisplayNames(
        game({ home: null, away: null, home_display: null, away_display: null }),
      ),
    ).toEqual({ home: null, away: null });
  });
});

describe("withTeamDisplayNames", () => {
  it("returns the unchanged log without game names", () => {
    const input = log();
    expect(withTeamDisplayNames(input, null)).toBe(input);
    expect(withTeamDisplayNames(input, undefined)).toBe(input);
  });

  it("renames both sides, the rows and the possession to the display names", () => {
    const input = log({
      events: [
        event(),
        event({ id: 2, team: "Wolves", event: "Strafe" }),
        event({ id: 3, team: null, event: "Spiel beendet" }),
      ],
    });

    const decorated = withTeamDisplayNames(input, teamDisplayNames(game()));

    expect(decorated.home.name).toBe("Lichtenberg Lions");
    expect(decorated.away.name).toBe("Nürnberg Renegades");
    expect(decorated.home).toMatchObject({ short_name: "Ravens" });
    expect(decorated.away).toMatchObject({ short_name: "Wolves" });
    expect(decorated.inPossession).toBe("Lichtenberg Lions");
    expect(decorated.events?.map((row) => row.team)).toEqual([
      "Lichtenberg Lions",
      "Nürnberg Renegades",
      null,
    ]);
  });

  it("maps a possession stored by team id or already by the display name", () => {
    const names = teamDisplayNames(game());
    const one = withTeamDisplayNames(log({ inPossession: "2" }), names);
    expect(one.inPossession).toBe("Nürnberg Renegades");

    const two = withTeamDisplayNames(
      log({ inPossession: "Lichtenberg Lions" }),
      names,
    );
    expect(two.inPossession).toBe("Lichtenberg Lions");
  });

  it("leaves unknown possession and row names untouched", () => {
    const input = log({
      inPossession: "Fremde",
      events: [event({ team: "Fremde" })],
    });
    const decorated = withTeamDisplayNames(input, teamDisplayNames(game()));
    expect(decorated.inPossession).toBe("Fremde");
    expect(decorated.events?.[0].team).toBe("Fremde");
  });

  it("preserves a null row team and a missing event list", () => {
    const names = teamDisplayNames(game());
    const withNull = withTeamDisplayNames(
      log({ events: [event({ team: null })] }),
      names,
    );
    expect(withNull.events?.[0].team).toBeNull();

    const withoutEvents = withTeamDisplayNames(log({ events: undefined }), names);
    expect(withoutEvents.events).toBeUndefined();
  });

  it("is idempotent and keeps the original short alias", () => {
    const names = teamDisplayNames(game());
    const once = withTeamDisplayNames(log(), names);
    const twice = withTeamDisplayNames(once, names);

    expect(twice.home.name).toBe("Lichtenberg Lions");
    expect(twice.home).toMatchObject({ short_name: "Ravens" });
    expect(twice.events?.[0].team).toBe("Lichtenberg Lions");
    expect(twice.inPossession).toBe("Lichtenberg Lions");
  });

  it("returns the same log when the names already match", () => {
    const input = log({
      home: team({ name: "Ravens" }),
      away: team({ id: 2, name: "Wolves" }),
      inPossession: "Ravens",
      events: [event({ team: "Ravens" })],
    });
    expect(
      withTeamDisplayNames(input, { home: "Ravens", away: "Wolves" }),
    ).toBe(input);
  });

  it("keeps unresolved placeholders when the game has no team", () => {
    const placeholder = log({
      home: team({ id: null, name: "Winner SF1" }),
      away: team({ id: null, name: "Winner SF2" }),
      inPossession: null,
      events: [event({ team: "Winner SF1" })],
    });
    expect(
      withTeamDisplayNames(placeholder, { home: null, away: null }),
    ).toBe(placeholder);
  });

  it("leaves a nameless side nameless even when the game names it", () => {
    const input = log({
      home: team({ id: 1, name: null }),
      inPossession: "   ",
      events: [event({ team: null })],
    });
    const decorated = withTeamDisplayNames(input, {
      home: "Lichtenberg Lions",
      away: "Nürnberg Renegades",
    });
    expect(decorated.home.name).toBeNull();
    expect(decorated.inPossession).toBe("   ");
    expect(decorated.events?.[0].team).toBeNull();
  });

  it("leaves a blank log team name blank when the game has no display", () => {
    const input = log({
      home: team({ id: 1, name: "" }),
      away: team({ id: null, name: "" }),
      inPossession: "",
      events: [event({ team: "" })],
    });
    expect(
      withTeamDisplayNames(input, { home: null, away: null }),
    ).toBe(input);
  });
});
