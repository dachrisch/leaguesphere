import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { FieldPositionBar } from "../components/FieldPositionBar";
import type { Game, Tick } from "../types";
import { game } from "./fixture";

const playTick: Tick = {
  text: "Pass: #7 - 4 Yards · QB #9 · 3rd & M · A12",
  type: "pass",
  team: "home",
  time: "2026-08-15T12:05:00+00:00",
};

const liveFullTierGame: Game = {
  ...game,
  tick_count: 2,
  ticks: [game.ticks[0], playTick],
};

// `game` has one `touchdown` tick (not a "full" tier type) -> points tier.
const pointsTierGame: Game = game;

describe("FieldPositionBar", () => {
  it("renders the latest down and distance for a live full-tier game", () => {
    render(<FieldPositionBar game={liveFullTierGame} />);
    expect(screen.getByText(/3rd & M/)).toBeInTheDocument();
  });

  it("renders nothing for a points-tier game", () => {
    const { container } = render(<FieldPositionBar game={pointsTierGame} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("renders nothing once the game is final", () => {
    const { container } = render(
      <FieldPositionBar game={{ ...liveFullTierGame, status: "beendet" }} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("shows the possessing team's name and the parsed spot", () => {
    render(<FieldPositionBar game={liveFullTierGame} />);
    expect(screen.getByText(game.home.full_name)).toBeInTheDocument();
    expect(screen.getByText(/A12/)).toBeInTheDocument();
  });

  it("renders nothing when the latest full-tier tick has no down/spot suffix", () => {
    const noSuffix: Game = {
      ...game,
      tick_count: 1,
      ticks: [
        {
          text: "Pass: #7 - 4 Yards",
          type: "pass",
          team: "home",
          time: "2026-08-15T12:05:00+00:00",
        },
      ],
    };
    const { container } = render(<FieldPositionBar game={noSuffix} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("skips a newer tick with no team and uses the next one that has both a team and a parseable spot", () => {
    // Newest-first order: the no-team tick is the most recent one and must
    // be skipped in favour of the next (older) qualifying tick.
    const leadingNoTeam: Game = {
      ...liveFullTierGame,
      ticks: [
        {
          text: "Pass: 4th & G · M",
          type: "pass",
          team: null,
          time: "2026-08-15T12:06:00+00:00",
        },
        ...liveFullTierGame.ticks,
      ],
    };
    render(<FieldPositionBar game={leadingNoTeam} />);
    expect(screen.getByText(/3rd & M/)).toBeInTheDocument();
    expect(screen.queryByText(/4th & G/)).not.toBeInTheDocument();
  });

  it("renders the away team's name when the away team has the ball", () => {
    const awayPlay: Game = {
      ...game,
      tick_count: 1,
      ticks: [
        {
          text: "Lauf: #12 - 2 Yards · 1st & G · M",
          type: "run",
          team: "away",
          time: "2026-08-15T12:07:00+00:00",
        },
      ],
    };
    render(<FieldPositionBar game={awayPlay} />);
    expect(screen.getByText(game.away.full_name)).toBeInTheDocument();
    expect(screen.getByText(/1st & G/)).toBeInTheDocument();
  });

  it("renders the 2nd-down ordinal and a B-side spot", () => {
    const secondDown: Game = {
      ...game,
      tick_count: 1,
      ticks: [
        {
          text: "Pass: #3 - 7 Yards · QB #9 · 2nd & M · B4,5",
          type: "pass",
          team: "home",
          time: "2026-08-15T12:08:00+00:00",
        },
      ],
    };
    render(<FieldPositionBar game={secondDown} />);
    expect(screen.getByText(/2nd & M/)).toBeInTheDocument();
    expect(screen.getByText(/B4\.5/)).toBeInTheDocument();
  });

  it("prefers the newest qualifying play (index 0) over an older one later in the array", () => {
    // Ticks arrive newest-first (backend orders `-created_time`): index 0 is
    // the real latest play, and a second qualifying tick sits later in the
    // array as an older play. The bar must show the one at index 0.
    const newestPlay: Tick = {
      text: "Lauf: #21 - 3 Yards · 1st & G · B10",
      type: "run",
      team: "away",
      time: "2026-08-15T12:11:00+00:00",
    };
    const olderPlay: Tick = playTick; // "3rd & M · A12", team home
    const newestFirst: Game = {
      ...game,
      tick_count: 2,
      ticks: [newestPlay, olderPlay],
    };

    render(<FieldPositionBar game={newestFirst} />);

    expect(screen.getByText(/1st & G/)).toBeInTheDocument();
    expect(screen.getByText(/B10/)).toBeInTheDocument();
    expect(screen.getByText(game.away.full_name)).toBeInTheDocument();
    expect(screen.queryByText(/3rd & M/)).not.toBeInTheDocument();
  });

  it("fills the full column with percentage geometry and a circular ball", () => {
    const { container } = render(<FieldPositionBar game={liveFullTierGame} />);
    const svg = container.querySelector("svg.lt-field-svg");
    expect(svg).not.toBeNull();
    expect(svg).not.toHaveAttribute("viewBox");
    expect(svg).not.toHaveAttribute("preserveAspectRatio");
    expect(svg).toHaveAttribute("role", "img");
    expect(svg).toHaveAttribute("aria-label", "Ballposition");

    const turf = svg?.querySelector("rect.lt-field-turf");
    expect(turf).toHaveAttribute("x", "0");
    expect(turf).toHaveAttribute("width", "100%");
    expect(turf).toHaveAttribute("height", "56");

    const homeZone = svg?.querySelector("rect.lt-field-no-run-zone-home");
    expect(homeZone).toHaveAttribute("width", "8%");
    const awayZone = svg?.querySelector("rect.lt-field-no-run-zone-away");
    expect(awayZone).toHaveAttribute("x", "92%");
    expect(awayZone).toHaveAttribute("width", "8%");

    const ball = svg?.querySelector("circle.lt-field-ball");
    expect(ball).toHaveAttribute("cx", "12%");
    expect(ball).toHaveAttribute("cy", "28");
    expect(Number(ball?.getAttribute("r"))).toBeGreaterThan(0);
  });

  it("places the line to gain at the goal-line percentage when it is goal", () => {
    const goalGame: Game = {
      ...game,
      tick_count: 1,
      ticks: [
        {
          text: "Lauf: #12 - 2 Yards · 1st & G · M",
          type: "run",
          team: "away",
          time: "2026-08-15T12:07:00+00:00",
        },
      ],
    };
    const { container } = render(<FieldPositionBar game={goalGame} />);
    const line = container.querySelector("line.lt-field-line-to-gain");
    expect(line).toHaveAttribute("x1", "8%");
    expect(line).toHaveAttribute("x2", "8%");
    expect(line).toHaveAttribute("y1", "0");
    expect(line).toHaveAttribute("y2", "56");
    expect(container.querySelector("circle.lt-field-ball")).toHaveAttribute(
      "cx",
      "50%",
    );
  });

  it("falls back to the plain `Nth` ordinal beyond 3rd down", () => {
    const fourthDown: Game = {
      ...game,
      tick_count: 1,
      ticks: [
        {
          text: "Sack: #52 - -4 Yards · 4th & G · A9",
          type: "sack",
          team: "home",
          time: "2026-08-15T12:09:00+00:00",
        },
      ],
    };
    render(<FieldPositionBar game={fourthDown} />);
    expect(screen.getByText(/4th & G/)).toBeInTheDocument();
    expect(screen.getByText(/A9/)).toBeInTheDocument();
  });
});
