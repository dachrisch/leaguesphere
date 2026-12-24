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

  it("renders a tablist with two tabs and the correct ARIA wiring", () => {
    render(<GameTabs game={game} allExpanded={false} onToggleAll={() => {}} />);

    const tablist = screen.getByRole("tablist");
    expect(tablist).toBeInTheDocument();

    const tabs = screen.getAllByRole("tab");
    expect(tabs).toHaveLength(2);

    const panel = screen.getByRole("tabpanel");
    expect(panel).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: /Spielplan/i })).toBeNull();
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

  it("shows the Statistik tab's box-score summary", () => {
    render(<GameTabs game={game} allExpanded={false} onToggleAll={() => {}} />);

    fireEvent.click(screen.getByRole("tab", { name: /Statistik/i }));

    expect(screen.getByRole("tabpanel")).toHaveTextContent(/First Downs/i);
  });

  it("keeps roving tabIndex and aria-controls consistent with two tabs", () => {
    render(<GameTabs game={game} allExpanded={false} onToggleAll={() => {}} />);

    const logTab = screen.getByRole("tab", { name: /Verlauf/i });
    const statsTab = screen.getByRole("tab", { name: /Statistik/i });
    expect(logTab).toHaveAttribute("tabIndex", "0");
    expect(statsTab).toHaveAttribute("tabIndex", "-1");

    fireEvent.click(statsTab);

    expect(logTab).toHaveAttribute("tabIndex", "-1");
    expect(statsTab).toHaveAttribute("tabIndex", "0");
    expect(
      document.getElementById(statsTab.getAttribute("aria-controls") as string),
    ).not.toHaveAttribute("hidden");
    expect(
      document.getElementById(logTab.getAttribute("aria-controls") as string),
    ).toHaveAttribute("hidden");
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

  it("does not ask for every tick while the Verlauf tab is showing, even for a live game", () => {
    const ensureAllTicks = vi.fn();
    render(
      <GameTabs
        game={game}
        allExpanded={false}
        onToggleAll={() => {}}
        onEnsureAllTicks={ensureAllTicks}
      />,
    );

    expect(ensureAllTicks).not.toHaveBeenCalled();
  });

  it("asks for every tick once the Statistik tab is opened for a live game", () => {
    const ensureAllTicks = vi.fn();
    render(
      <GameTabs
        game={game}
        allExpanded={false}
        onToggleAll={() => {}}
        onEnsureAllTicks={ensureAllTicks}
      />,
    );
    expect(ensureAllTicks).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("tab", { name: /Statistik/i }));

    expect(ensureAllTicks).toHaveBeenCalledTimes(1);
  });

  it("asks for every tick once the Statistik tab is opened for a finished (non-live) game", () => {
    const ensureAllTicks = vi.fn();
    const finished = { ...game, status: "beendet" };
    render(
      <GameTabs
        game={finished}
        allExpanded={false}
        onToggleAll={() => {}}
        onEnsureAllTicks={ensureAllTicks}
      />,
    );
    expect(ensureAllTicks).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("tab", { name: /Statistik/i }));

    expect(ensureAllTicks).toHaveBeenCalledTimes(1);
  });

  it("does not ask again for a game that is already fully loaded", () => {
    const ensureAllTicks = vi.fn();
    render(
      <GameTabs
        game={game}
        allExpanded
        onToggleAll={() => {}}
        onEnsureAllTicks={ensureAllTicks}
      />,
    );

    fireEvent.click(screen.getByRole("tab", { name: /Statistik/i }));
    fireEvent.click(screen.getByRole("tab", { name: /Verlauf/i }));

    expect(ensureAllTicks).not.toHaveBeenCalled();
  });

  it("asks only once per game, even across re-renders and repeated tab switches", () => {
    const ensureAllTicks = vi.fn();
    const { rerender } = render(
      <GameTabs
        game={game}
        allExpanded={false}
        onToggleAll={() => {}}
        onEnsureAllTicks={ensureAllTicks}
      />,
    );
    fireEvent.click(screen.getByRole("tab", { name: /Statistik/i }));
    expect(ensureAllTicks).toHaveBeenCalledTimes(1);

    rerender(
      <GameTabs
        game={{ ...game }}
        allExpanded={false}
        onToggleAll={() => {}}
        onEnsureAllTicks={ensureAllTicks}
      />,
    );
    fireEvent.click(screen.getByRole("tab", { name: /Verlauf/i }));
    fireEvent.click(screen.getByRole("tab", { name: /Statistik/i }));

    expect(ensureAllTicks).toHaveBeenCalledTimes(1);
  });

  it("asks again for a different game once its Statistik tab is opened", () => {
    const ensureAllTicks = vi.fn();
    const { rerender } = render(
      <GameTabs
        game={game}
        allExpanded={false}
        onToggleAll={() => {}}
        onEnsureAllTicks={ensureAllTicks}
      />,
    );
    fireEvent.click(screen.getByRole("tab", { name: /Statistik/i }));
    expect(ensureAllTicks).toHaveBeenCalledTimes(1);
    ensureAllTicks.mockClear();

    rerender(
      <GameTabs
        game={{ ...game, gameId: 99 }}
        allExpanded={false}
        onToggleAll={() => {}}
        onEnsureAllTicks={ensureAllTicks}
      />,
    );

    expect(ensureAllTicks).toHaveBeenCalledTimes(1);
  });

  it("keeps every tab's aria-controls resolvable, even while hidden", () => {
    render(<GameTabs game={game} allExpanded={false} onToggleAll={() => {}} />);

    const tabs = screen.getAllByRole("tab");
    expect(tabs).toHaveLength(2);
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
