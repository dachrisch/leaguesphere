/**
 * Reloading between a touchdown and its extra point (#3486): the log restores
 * the try prompt and the finish guard, though both live only in screen state.
 */
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from "vitest";

import "fake-indexeddb/auto";
import { IDBFactory } from "fake-indexeddb";

import { apiGet } from "../api/client";
import type { Game, GameLog } from "../api/types";
import { TeamLogosProvider } from "../app/teamLogos";
import { resetSnapshotStore } from "../offline/snapshot";
import { resetRuntime } from "../session/runtime";
import TrackingScreen from "./Tracking";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return {
    ...actual,
    apiGet: vi.fn(),
    apiPost: vi.fn(),
    apiPut: vi.fn(),
    apiDelete: vi.fn(),
  };
});

const apiGetMock = apiGet as unknown as Mock;

const game: Game = {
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
  status: "1. Halbzeit",
  id_home: "11",
  id_away: "12",
  passcheck: true,
};

const team = (id: number, name: string) => ({
  id,
  name,
  score: 0,
  firsthalf: { score: 0, entries: [] },
  secondhalf: { score: 0, entries: [] },
});

const reloadedLog: GameLog = {
  gameId: 42,
  isFirstHalf: true,
  inPossession: "Ravens",
  events: [
    {
      id: 20,
      sequence: 3,
      seq: 20,
      team: "Ravens",
      event: "Touchdown",
      player: 23,
      input: null,
      half: 1,
      cop: false,
      isDeleted: false,
      time: new Date(2026, 9, 26, 12, 0).toISOString(),
    },
  ],
  home: team(1, "Ravens"),
  away: team(2, "Wolves"),
};

beforeEach(() => {
  vi.stubGlobal("indexedDB", new IDBFactory());
  resetRuntime();
  resetSnapshotStore();
  apiGetMock.mockImplementation((path: string) => {
    if (path === "/api/gamelog/42") {
      return Promise.resolve(reloadedLog);
    }
    if (path === "/api/game/42/setup") {
      return Promise.resolve({});
    }
    return Promise.resolve([]);
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("tracking reload between touchdown and extra point", () => {
  it("restores the try prompt and the finish guard", async () => {
    const onFinalize = vi.fn();
    render(
      <TeamLogosProvider logos={new Map()}>
        <TrackingScreen
          game={game}
          initialLog={reloadedLog}
          onFinalize={onFinalize}
        />
      </TeamLogosProvider>
    );

    const prompt = await screen.findByRole("group", {
      name: "Extrapunkt Ravens",
    });
    expect(prompt).toHaveTextContent("#23");
    expect(screen.getByRole("button", { name: "Halbzeit" })).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "Spiel beenden" }));
    expect(onFinalize).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent("Extrapunkt");
  });
});
