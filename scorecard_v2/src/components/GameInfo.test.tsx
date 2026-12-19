import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Game, GameLog, GameLogTeam } from "../api/types";
import GameInfo from "./GameInfo";

const TEAM: GameLogTeam = {
  id: 1,
  name: "Ravens",
  score: 7,
  firsthalf: { score: 3, entries: [] },
  secondhalf: { score: 4, entries: [] },
};

const LOG: GameLog = {
  gameId: 1,
  isFirstHalf: true,
  home: TEAM,
  away: { ...TEAM, id: 2, name: "Wolves" },
};

function game(overrides: Partial<Game> = {}): Game {
  return {
    id: 1,
    scheduled: "13:30:00",
    field: 2,
    officials: "M. Klein",
    officialsId: 4,
    stage: "Vorrunde",
    standing: "",
    home: "Ravens",
    away: "Wolves",
    points_home: null,
    points_away: null,
    status: "Geplant",
    id_home: "11",
    id_away: "12",
    ...overrides,
  } as Game;
}

function renderInfo({
  passcheck,
  officials = null,
  officialsUnavailable = false,
  scheduled,
}: {
  passcheck?: boolean;
  officials?: Parameters<typeof GameInfo>[0]["officials"];
  officialsUnavailable?: boolean;
  scheduled?: string;
}) {
  render(
    <GameInfo
      game={game({
        passcheck,
        ...(scheduled === undefined ? {} : { scheduled }),
      })}
      log={LOG}
      officials={officials}
      officialsUnavailable={officialsUnavailable}
      people={[]}
      setup={null}
    />,
  );
}

describe("GameInfo", () => {
  it("says a checked passcheck and lists the officials", () => {
    renderInfo({
      passcheck: true,
      officials: [
        { id: 1, official: 7, name: "Klein", position: "SR" },
      ],
    });

    expect(screen.getByText("Geprüft")).toBeInTheDocument();
    expect(screen.getByText("Klein")).toBeInTheDocument();
  });

  it("says an unchecked passcheck and that the officials failed to load", () => {
    renderInfo({ passcheck: false, officialsUnavailable: true });

    expect(screen.getByText("Nicht geprüft")).toBeInTheDocument();
    expect(
      screen.getByText("Offizielle konnten nicht geladen werden"),
    ).toBeInTheDocument();
  });

  it("says an unknown passcheck while the officials load", () => {
    renderInfo({});

    expect(screen.getByText("Unbekannt")).toBeInTheDocument();
    expect(
      screen.getByText("Offizielle werden geladen …"),
    ).toBeInTheDocument();
  });

  it("says when no official is entered and the kick-off is unknown", () => {
    renderInfo({ officials: [], scheduled: "" });

    expect(
      screen.getByText("Keine Offiziellen eingetragen"),
    ).toBeInTheDocument();
    expect(screen.getByText(/– · Feld 2/)).toBeInTheDocument();
  });
});
