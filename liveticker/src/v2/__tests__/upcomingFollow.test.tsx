import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { GamedaySection } from "../components/GamedaySection";
import { LivetickerProvider } from "../context/LivetickerContext";
import type { Game, Team } from "../types";
import { game } from "./fixture";

const minutesFromNow = (minutes: number) =>
  new Date(Date.now() + minutes * 60_000).toISOString();

function team(id: number, name: string): Team {
  return {
    ...game.home,
    id,
    name,
    full_name: name,
    display_name: name,
    score: null,
    fh: null,
    sh: null,
    isInPossession: false,
  };
}

function scheduled(
  id: number,
  home: string,
  away: string,
  minutes: number,
  extra: Partial<Game> = {},
): Game {
  return {
    ...game,
    gameId: id,
    status: "Geplant",
    scheduled_at: minutesFromNow(minutes),
    time: "13:00",
    tick_count: 0,
    ticks: [],
    home: team(100 + id * 2, home),
    away: team(101 + id * 2, away),
    ...extra,
  };
}

const liveGame: Game = {
  ...game,
  gameId: 1,
  home: team(1, "Live Home"),
  away: team(2, "Live Away"),
};

const firstUpcoming = scheduled(10, "First Home", "First Away", 60);
const secondUpcoming = scheduled(11, "Second Home", "Second Away", 120);

const GAMEDAY_PATH = "/liveticker/v2/gameday/2/";
const gamePath = (id: number) => `/liveticker/v2/gameday/2/game/${id}/`;

function renderApp(games: Game[], path = GAMEDAY_PATH) {
  window.history.replaceState({}, "", path);
  return render(
    <LivetickerProvider initialGames={games}>
      <App />
    </LivetickerProvider>,
  );
}

function stubPush() {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({
      ok: true,
      status: 200,
      json: async () => ({ enabled: true, vapid_public_key: "key" }),
    })),
  );
  vi.stubGlobal("matchMedia", vi.fn(() => ({ matches: false })));
  vi.stubGlobal("Notification", {
    permission: "default",
    requestPermission: vi.fn(async () => "default"),
  });
  vi.stubGlobal("PushManager", class {});
  Object.defineProperty(navigator, "serviceWorker", {
    configurable: true,
    value: {
      ready: Promise.resolve({
        pushManager: {
          getSubscription: vi.fn(async () => null),
          subscribe: vi.fn(),
        },
      }),
    },
  });
}

beforeEach(() => {
  window.history.replaceState({}, "", "/liveticker/v2/");
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  delete (navigator as { serviceWorker?: unknown }).serviceWorker;
  window.history.replaceState({}, "", "/");
});

describe("upcoming game follow bell", () => {
  it("puts the bell in the NoLive panel for the scheduled game named in the URL", async () => {
    stubPush();
    renderApp([firstUpcoming], gamePath(firstUpcoming.gameId));

    expect(document.querySelector(".lt-board-card")).toBeNull();
    const panel = document.querySelector(".lt-no-live") as HTMLElement;
    expect(panel).toHaveTextContent("First Home");
    expect(panel).toHaveTextContent("First Away");

    const bell = within(panel).getByRole("button", {
      name: "Benachrichtigungen",
    });
    await userEvent.click(bell);

    const dialog = screen.getByRole("dialog", { name: "Benachrichtigungen" });
    expect(dialog).toBeInTheDocument();
    const sheetTitle = within(dialog).getByRole("heading", {
      name: "Benachrichtigungen",
    });
    expect(sheetTitle).toHaveClass("lt-sheet-title");
    expect(sheetTitle).not.toHaveClass("lt-no-live-title");
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: "First Home" }),
      ).toBeInTheDocument(),
    );
    expect(
      screen.getByRole("button", { name: "First Away" }),
    ).toBeInTheDocument();
  });

  it("shows the second upcoming game named in the URL and keeps the earliest in Next", async () => {
    const share = vi.fn(async () => undefined);
    vi.stubGlobal("navigator", {
      share,
      clipboard: { writeText: vi.fn() },
    });
    renderApp([firstUpcoming, secondUpcoming], gamePath(secondUpcoming.gameId));

    const panel = document.querySelector(".lt-no-live") as HTMLElement;
    expect(panel).toHaveTextContent("Second Home");
    expect(panel).toHaveTextContent("Second Away");
    expect(panel).not.toHaveTextContent("First Home");
    expect(within(panel).getByRole("heading")).toHaveTextContent(
      "Kommendes Spiel",
    );
    expect(panel).toHaveAttribute("aria-label", "Kein Spiel live");
    expect(panel.querySelector(".lt-no-live button[aria-label='Benachrichtigungen']")).not.toBeNull();

    const next = document.querySelector(".lt-upcoming") as HTMLElement;
    expect(next).toHaveTextContent("First Home");
    expect(next).not.toHaveTextContent("Second Home");

    await userEvent.click(
      within(document.querySelector(".lt-topbar") as HTMLElement).getByRole(
        "button",
        { name: "Ticker teilen" },
      ),
    );
    expect(share).toHaveBeenCalledTimes(1);
    const payload = share.mock.calls[0] as unknown as { url: string }[];
    expect(new URL(payload[0].url).pathname).toBe(gamePath(secondUpcoming.gameId));
  });

  it("keeps the automatic next game panel and list when no game is named", () => {
    renderApp([firstUpcoming, secondUpcoming], GAMEDAY_PATH);

    const panel = document.querySelector(".lt-no-live") as HTMLElement;
    expect(panel).toHaveTextContent("First Home");
    expect(within(panel).getByRole("heading")).toHaveTextContent(
      "Nächstes Spiel",
    );
    expect(panel).toHaveAttribute("aria-label", "Kein Spiel live");
    expect(
      within(panel).getByRole("button", { name: "Benachrichtigungen" }),
    ).toBeInTheDocument();
    const next = document.querySelector(".lt-upcoming") as HTMLElement;
    expect(next).toHaveTextContent("Second Home");
    expect(next).not.toHaveTextContent("First Home");
  });

  it("shows a named upcoming game instead of a live game while keeping the live strip", async () => {
    renderApp([liveGame, firstUpcoming, secondUpcoming], gamePath(secondUpcoming.gameId));

    expect(document.querySelector(".lt-live-strip")).not.toBeNull();
    const panel = document.querySelector(".lt-no-live") as HTMLElement;
    expect(panel).toHaveTextContent("Second Home");
    expect(panel).toHaveTextContent("Noch nicht gestartet");
    expect(panel).not.toHaveTextContent("Kein Spiel läuft");
    expect(panel).toHaveAttribute("aria-label", "Kommendes Spiel");
    expect(document.querySelector(".lt-board-card")).toBeNull();
    const liveTabs = Array.from(
      document.querySelectorAll<HTMLButtonElement>(".lt-live-tab"),
    );
    expect(liveTabs.length).toBeGreaterThan(0);
    for (const tab of liveTabs) {
      expect(tab).toHaveAttribute("aria-pressed", "false");
      expect(tab).not.toHaveClass("lt-live-tab-active");
    }

    await userEvent.click(screen.getByRole("button", { name: /F1/ }));
    expect(window.location.pathname).toBe(gamePath(liveGame.gameId));
    expect(document.querySelector(".lt-board-card")).not.toBeNull();
  });

  it("shows the normal game detail once the named upcoming game goes live", () => {
    const props = {
      group: { gameday: game.gameday, league: game.league, games: [firstUpcoming, secondUpcoming] },
      now: new Date(),
      selectedId: secondUpcoming.gameId,
      all: false,
      autoSelect: false,
      onSelect: vi.fn(),
      onToggleAll: vi.fn(),
      onEnsureAllTicks: vi.fn(),
    };
    const { rerender } = render(<GamedaySection {...props} />);
    expect(document.querySelector(".lt-no-live")).toHaveTextContent("Second Home");

    const nowLive: Game = { ...secondUpcoming, status: "1. Halbzeit" };
    rerender(
      <GamedaySection
        {...props}
        group={{ ...props.group, games: [firstUpcoming, nowLive] }}
      />,
    );
    expect(document.querySelector(".lt-no-live")).toBeNull();
    const board = document.querySelector(".lt-board-card");
    expect(board).not.toBeNull();
    expect(board).toHaveTextContent("Second Home");
    expect(board).toHaveTextContent("Second Away");
  });

  it("has no bell on a cancelled gameday but shares the gameday page", async () => {
    const share = vi.fn(async () => undefined);
    vi.stubGlobal("navigator", {
      share,
      clipboard: { writeText: vi.fn() },
    });
    const cancelled = scheduled(12, "Cancelled Home", "Cancelled Away", 60, {
      gameday: {
        ...game.gameday,
        notice: { kind: "cancel", message: "Abgesagt wegen Sturm" },
      },
    });
    renderApp([cancelled], gamePath(cancelled.gameId));

    expect(document.querySelector(".lt-no-live-cancelled")).not.toBeNull();
    expect(
      screen.queryByRole("button", { name: "Benachrichtigungen" }),
    ).not.toBeInTheDocument();
    const headerShare = within(
      document.querySelector(".lt-topbar") as HTMLElement,
    ).getByRole("button", { name: "Ticker teilen" });
    await userEvent.click(headerShare);
    expect(share).toHaveBeenCalledTimes(1);
    const payload = share.mock.calls[0] as unknown as { url: string }[];
    expect(new URL(payload[0].url).pathname).toBe(GAMEDAY_PATH);
  });

  it("has no bell when there is no upcoming game", () => {
    renderApp([], GAMEDAY_PATH);

    expect(document.querySelector(".lt-no-live")).not.toBeNull();
    expect(
      screen.queryByRole("button", { name: "Benachrichtigungen" }),
    ).not.toBeInTheDocument();
  });

  it("renders a gameday without games or a header share", () => {
    render(
      <GamedaySection
        group={{ gameday: game.gameday, league: game.league, games: [] }}
        now={new Date()}
        selectedId={null}
        all={false}
        autoSelect={false}
        onSelect={vi.fn()}
        onToggleAll={vi.fn()}
        onEnsureAllTicks={vi.fn()}
      />,
    );

    expect(document.querySelector(".lt-topbar")).not.toBeNull();
    expect(
      screen.queryByRole("button", { name: "Ticker teilen" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Benachrichtigungen" }),
    ).not.toBeInTheDocument();
  });
});
