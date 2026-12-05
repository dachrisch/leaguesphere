import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from "vitest";

import { apiGet } from "./api/client";
import type { Game, Gameday } from "./api/types";
import App from "./App";
import { resetSnapshotStore } from "./offline/snapshot";
import { resetRuntime } from "./session/runtime";

vi.mock("./api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./api/client")>();
  return { ...actual, apiGet: vi.fn() };
});

const apiGetMock = apiGet as unknown as Mock;

const GAMEDAY: Gameday = {
  id: 1,
  name: "Testtag",
  season: 1,
  league: 2,
  league_display: "Liga",
  date: "2026-10-26",
  start: "10:00",
  format: "6_2",
  author: 1,
  address: "Sportplatz",
  status: "PUBLISHED",
  published_at: null,
  updated_at: "2026-10-26T08:00:00Z",
  resource_urls: [],
};

const TEAMS_PATH = "/api/teams/?page_size=1000";
const RAVENS_LOGO = "https://example.test/media/teammanager/logos/ravens.png";

const GAME: Game = {
  id: 42,
  scheduled: "13:30:00",
  field: 2,
  officials: "Crew Rhein",
  officialsId: 7,
  stage: "Vorrunde",
  standing: "",
  home: "Ravens",
  away: "Wolves",
  points_home: null,
  points_away: null,
  status: "Geplant",
  id_home: "11",
  id_away: "12",
  passcheck: true,
};

const TEAMS_PAGE = {
  count: 1,
  next: null,
  previous: null,
  results: [
    {
      id: 1,
      name: "Ravens",
      description: "Ravens",
      logo: RAVENS_LOGO,
    },
  ],
};

afterEach(async () => {
  // A guard's `history.back()` is asynchronous; let it settle before the next
  // test resets the URL.
  await new Promise((resolve) => setTimeout(resolve, 0));
  vi.restoreAllMocks();
  globalThis.history.replaceState(null, "", "/");
});

beforeEach(async () => {
  await new Promise((resolve) => setTimeout(resolve, 0));
  resetRuntime();
  resetSnapshotStore();
  apiGetMock.mockReset();
  apiGetMock.mockImplementation((path: string) => {
    if (path === "/api/gameday/list/") {
      return Promise.resolve([GAMEDAY]);
    }
    if (path === "/accounts/auth/user/") {
      return Promise.resolve({ id: 1, username: "crew" });
    }
    return Promise.reject(new Error(`unexpected GET ${path}`));
  });
});

describe("App", () => {
  it("renders the gameday heading", () => {
    render(<App />);

    expect(
      screen.getByRole("heading", { name: "Meine Spieltage" }),
    ).toBeInTheDocument();
  });

  it("renders the gamedays the API answered", async () => {
    render(<App />);

    expect(
      await screen.findByRole("button", { name: /Testtag/ }),
    ).toBeInTheDocument();
  });

  it("reads the team directory once per boot", async () => {
    apiGetMock.mockImplementation((path: string) => {
      if (path === "/api/gameday/list/") {
        return Promise.resolve([GAMEDAY]);
      }
      if (path === "/accounts/auth/user/") {
        return Promise.resolve({ id: 1, username: "crew" });
      }
      if (path === TEAMS_PATH) {
        return Promise.resolve(TEAMS_PAGE);
      }
      return Promise.reject(new Error(`unexpected GET ${path}`));
    });

    render(<App />);
    await screen.findByRole("button", { name: /Testtag/ });

    expect(
      apiGetMock.mock.calls.filter(([path]) => path === TEAMS_PATH),
    ).toHaveLength(1);
  });

  it("shows the logo the directory delivered on the games screen", async () => {
    // Boot → directory → games → row: this is the wiring a missing provider
    // would break, so it asserts the <img>, not the request.
    apiGetMock.mockImplementation((path: string) => {
      if (path === "/api/gameday/list/") {
        return Promise.resolve([GAMEDAY]);
      }
      if (path === "/accounts/auth/user/") {
        return Promise.resolve({ id: 1, username: "crew" });
      }
      if (path === TEAMS_PATH) {
        return Promise.resolve(TEAMS_PAGE);
      }
      if (path === "/api/gameday/1/officials/crew") {
        return Promise.resolve([GAME]);
      }
      return Promise.reject(new Error(`unexpected GET ${path}`));
    });

    render(<App />);
    await userEvent.click(
      await screen.findByRole("button", { name: /Testtag/ }),
    );
    const row = await screen.findByRole("button", {
      name: /Ravens gegen Wolves/,
    });
    const logo = row.querySelector("img");

    await waitFor(() =>
      expect(logo).toHaveAttribute("src", RAVENS_LOGO),
    );
    expect(logo).toHaveAttribute("alt", "");
  });

  it("asks before browser back leaves an open game", async () => {
    globalThis.history.replaceState(null, "", "/scorecard/v2/?game=42");
    apiGetMock.mockImplementation((path: string) => {
      if (path === "/api/game/42/summary") {
        return Promise.resolve({ game: GAME, gameday: GAMEDAY });
      }
      if (path === "/api/gameday/list/") {
        return Promise.resolve([GAMEDAY]);
      }
      if (path === "/accounts/auth/user/") {
        return Promise.resolve({ id: 1, username: "crew" });
      }
      return Promise.reject(new Error(`unexpected GET ${path}`));
    });
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    vi.spyOn(window.history, "back").mockImplementation(() => {});

    const { unmount } = render(<App />);
    await screen.findByRole("heading", { name: "Spiel vorbereiten" });
    await waitFor(() =>
      expect(globalThis.history.state?.scorecardGuard).toBe(true),
    );
    window.dispatchEvent(new PopStateEvent("popstate"));

    expect(confirm).toHaveBeenCalledWith(
      "Spiel verlassen? Du musst dich danach neu anmelden.",
    );
    unmount();
  });

  it("installs one leave guard per game, not per phase", async () => {
    globalThis.history.replaceState(null, "", "/scorecard/v2/?game=42");
    apiGetMock.mockImplementation((path: string) => {
      if (path === "/api/game/42/summary") {
        return Promise.resolve({ game: GAME, gameday: GAMEDAY });
      }
      if (path === "/api/gameday/list/") {
        return Promise.resolve([GAMEDAY]);
      }
      if (path === "/accounts/auth/user/") {
        return Promise.resolve({ id: 1, username: "crew" });
      }
      return Promise.reject(new Error(`unexpected GET ${path}`));
    });
    const push = vi.spyOn(window.history, "pushState");
    vi.spyOn(window.history, "back").mockImplementation(() => {});

    const { unmount } = render(<App />);
    await screen.findByRole("heading", { name: "Spiel vorbereiten" });

    await waitFor(() => expect(push).toHaveBeenCalledTimes(1));
    unmount();
  });

  it("keeps the game URL after the guard is cleaned up", async () => {
    globalThis.history.replaceState(null, "", "/scorecard/v2/?game=42");
    apiGetMock.mockImplementation((path: string) => {
      if (path === "/api/game/42/summary") {
        return Promise.resolve({ game: GAME, gameday: GAMEDAY });
      }
      if (path === "/api/gameday/list/") {
        return Promise.resolve([GAMEDAY]);
      }
      if (path === "/accounts/auth/user/") {
        return Promise.resolve({ id: 1, username: "crew" });
      }
      return Promise.reject(new Error(`unexpected GET ${path}`));
    });
    vi.spyOn(window.history, "back").mockImplementation(() => {});

    const { unmount } = render(<App />);
    await screen.findByRole("heading", { name: "Spiel vorbereiten" });
    // The setup screen can show before the gameday is known; until then the
    // address is the app root, so wait for the game's own path.
    await waitFor(() =>
      expect(globalThis.location.pathname).toContain("/game/"),
    );

    unmount();
    expect(globalThis.location.pathname).toContain("/game/");
  });

  it("shows the gamedays even when the team directory fails", async () => {
    // The default mock rejects every path but the gameday list and the user.
    render(<App />);

    expect(
      await screen.findByRole("button", { name: /Testtag/ }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
