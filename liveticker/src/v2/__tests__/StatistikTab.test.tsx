import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { StatistikTab } from "../components/StatistikTab";
import { game } from "./fixture";

describe("StatistikTab", () => {
  it("shows a placeholder for a result-only game", () => {
    const resultOnlyGame = { ...game, tick_count: 0, ticks: [] };

    render(<StatistikTab game={resultOnlyGame} />);

    expect(screen.getByText(/Noch keine Statistik/i)).toBeInTheDocument();
  });

  it("shows first-down counts for a points-tier game", () => {
    render(<StatistikTab game={game} />);

    expect(screen.getByText(/First Downs/i)).toBeInTheDocument();
  });

  it("does not repeat the half scores already shown on the score card", () => {
    render(<StatistikTab game={game} />);

    expect(screen.queryByText(/1\. HZ 7:6/i)).not.toBeInTheDocument();
    expect(document.querySelector(".lt-stats-halves")).toBeNull();
  });

  it("labels each team's row with teamDisplayName (not the raw name) and shows its stat counts", () => {
    const pointsTierGame = {
      ...game,
      home: { ...game.home, display_name: "Walldorf Wanderers (fan name)" },
      tick_count: 2,
      ticks: [
        { text: "First Down", type: "first_down", team: "home" as const, time: game.time },
        { text: "Strafe", type: "penalty", team: "away" as const, time: game.time },
      ],
    };

    render(<StatistikTab game={pointsTierGame} />);

    expect(screen.queryByText(game.home.name)).not.toBeInTheDocument();
    const homeRow = screen
      .getByText("Walldorf Wanderers (fan name)")
      .closest("tr");
    const awayRow = screen.getByText(game.away.name).closest("tr");
    expect(homeRow).not.toBeNull();
    expect(awayRow).not.toBeNull();
    expect(homeRow).toHaveTextContent("1");
    expect(awayRow).toHaveTextContent("1");
  });

  it("renders zero counts for both teams in a full-tier game with no countable ticks", () => {
    const fullTierGame = {
      ...game,
      tick_count: 1,
      ticks: [
        {
          text: "Pass: #7 - 4 Yards · QB #9 · 3rd & M · A12",
          type: "pass",
          team: "home" as const,
          time: game.time,
        },
      ],
    };

    render(<StatistikTab game={fullTierGame} />);

    const homeRow = screen.getByText(game.home.name).closest("tr");
    const awayRow = screen.getByText(game.away.name).closest("tr");
    expect(homeRow).toHaveTextContent("0");
    expect(awayRow).toHaveTextContent("0");
  });
});
