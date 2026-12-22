import { render as renderComponent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Game } from "../api/types";
import { TeamLogosProvider } from "../app/teamLogos";
import GameList, { WIDE_LIST_QUERY } from "./GameList";

type GameOverrides = Omit<Partial<Game>, "status"> & { status?: string };

function makeGame(overrides: GameOverrides = {}): Game {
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

function desktop(): void {
  vi.stubGlobal(
    "matchMedia",
    vi.fn((query: string) => ({
      matches: query === WIDE_LIST_QUERY,
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })),
  );
}

function renderWithLogos(logos: Map<string, string>, games: Game[]) {
  return renderComponent(
    <TeamLogosProvider logos={logos}>
      <GameList games={games} onResume={vi.fn()} onSelect={vi.fn()} />
    </TeamLogosProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("GameList fan display names and logos", () => {
  const HOME_LOGO = "https://example.test/media/teammanager/logos/ravens.png";
  const AWAY_LOGO = "https://example.test/media/teammanager/logos/wolves.png";

  it("prefers the additive fan display names over the full descriptions", () => {
    renderWithLogos(new Map(), [
      makeGame({
        home: "SV BVB 49 e.V. Herren",
        away: "NǬrnberg Renegades e.V. Herren",
        home_display: "Lichtenberg Lions",
        away_display: "NǬrnberg Renegades",
      }),
    ]);

    expect(
      screen.getByRole("button", {
        name: /Lichtenberg Lions gegen NǬrnberg Renegades/,
      }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/SV BVB 49 e.V./)).not.toBeInTheDocument();
  });

  it("finds logos by the full name when the fan display is disambiguated", () => {
    desktop();
    renderWithLogos(
      new Map([
        ["club same b", HOME_LOGO],
        ["wolves", AWAY_LOGO],
      ]),
      [
        makeGame({
          home: "Club Same B",
          away: "Wolves",
          home_display: "Club Same II",
          away_display: "Wolves",
        }),
        makeGame({ id: 2, field: 1, home: "Home Two", away: "Away Two" }),
      ],
    );

    const timetable = screen.getByRole("region", { name: "Feldplan" });
    const images = Array.from(timetable.querySelectorAll("img"));
    expect(images.map((image) => image.getAttribute("src"))).toEqual([
      HOME_LOGO,
      AWAY_LOGO,
    ]);
  });
});
