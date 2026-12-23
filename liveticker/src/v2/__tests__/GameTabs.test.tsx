import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { GameTabs } from "../components/GameTabs";
import { game } from "./fixture";

describe("GameTabs", () => {
  it("shows Verlauf by default and switches to Statistik on click", () => {
    render(<GameTabs game={game} allExpanded={false} onToggleAll={() => {}} />);

    expect(screen.getByRole("tab", { name: /Verlauf/i })).toHaveAttribute(
      "aria-selected",
      "true",
    );

    fireEvent.click(screen.getByRole("tab", { name: /Statistik/i }));

    expect(screen.getByRole("tab", { name: /Statistik/i })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(screen.getByRole("tab", { name: /Verlauf/i })).toHaveAttribute(
      "aria-selected",
      "false",
    );
    expect(screen.queryByText(game.ticks[0].text)).not.toBeInTheDocument();
  });

  it("renders a tablist with three tabs and the correct ARIA wiring", () => {
    render(<GameTabs game={game} allExpanded={false} onToggleAll={() => {}} />);

    const tablist = screen.getByRole("tablist");
    expect(tablist).toBeInTheDocument();

    const tabs = screen.getAllByRole("tab");
    expect(tabs).toHaveLength(3);

    const panel = screen.getByRole("tabpanel");
    expect(panel).toBeInTheDocument();
  });

  it("renders today's EventList in the Verlauf tab with the same props", () => {
    const toggle = vi.fn();
    render(
      <GameTabs
        game={{ ...game, tick_count: 9 }}
        allExpanded={false}
        onToggleAll={toggle}
      />,
    );

    const button = screen.getByRole("button", { name: "Alle 9 Ereignisse" });
    expect(button).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(button);
    expect(toggle).toHaveBeenCalled();
  });

  it("shows a stub placeholder for the Statistik tab", () => {
    render(<GameTabs game={game} allExpanded={false} onToggleAll={() => {}} />);

    fireEvent.click(screen.getByRole("tab", { name: /Statistik/i }));

    expect(screen.getByRole("tabpanel")).toHaveTextContent(
      /Statistik folgt/i,
    );
  });

  it("switches to the Spielplan tab, which is a stub for now", () => {
    render(<GameTabs game={game} allExpanded={false} onToggleAll={() => {}} />);

    fireEvent.click(screen.getByRole("tab", { name: /Spielplan/i }));

    expect(screen.getByRole("tab", { name: /Spielplan/i })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("links to the gameday schedule from the Spielplan tab", () => {
    render(<GameTabs game={game} allExpanded={false} onToggleAll={() => {}} />);

    fireEvent.click(screen.getByRole("tab", { name: /Spielplan/i }));

    expect(screen.getByRole("link")).toHaveAttribute(
      "href",
      expect.stringContaining(`/gamedays/gameday/${game.gameday.id}/`),
    );
  });

  it("shows the field position bar above the event list for a live full-tier game", () => {
    const fullTierGame = {
      ...game,
      tick_count: 2,
      ticks: [
        game.ticks[0],
        {
          text: "Pass: #7 - 4 Yards · QB #9 · 3rd & M · A12",
          type: "pass",
          team: "home" as const,
          time: "2026-08-15T12:05:00+00:00",
        },
      ],
    };
    const { container } = render(
      <GameTabs game={fullTierGame} allExpanded={false} onToggleAll={() => {}} />,
    );

    const fieldBar = container.querySelector(".lt-field-bar");
    const events = container.querySelector(".lt-events-card");
    expect(fieldBar).not.toBeNull();
    expect(events).not.toBeNull();
    expect(
      (fieldBar as Element).compareDocumentPosition(events as Element) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it("renders no field bar for the default points-tier fixture (unaffected by the bar's wiring)", () => {
    render(<GameTabs game={game} allExpanded={false} onToggleAll={() => {}} />);

    expect(screen.queryByText(/& [GM]/)).not.toBeInTheDocument();
  });

  it("keeps every tab's aria-controls resolvable, even while hidden", () => {
    render(<GameTabs game={game} allExpanded={false} onToggleAll={() => {}} />);

    const tabs = screen.getAllByRole("tab");
    expect(tabs).toHaveLength(3);
    for (const tab of tabs) {
      const panelId = tab.getAttribute("aria-controls");
      expect(panelId).not.toBeNull();
      const panel = document.getElementById(panelId as string);
      expect(panel).not.toBeNull();
      expect(panel).toHaveAttribute("role", "tabpanel");
    }

    fireEvent.click(screen.getByRole("tab", { name: /Statistik/i }));

    const logTab = screen.getByRole("tab", { name: /Verlauf/i });
    const logPanel = document.getElementById(
      logTab.getAttribute("aria-controls") as string,
    );
    expect(logPanel).not.toBeNull();
    expect(logPanel).toHaveAttribute("hidden");
  });
});
