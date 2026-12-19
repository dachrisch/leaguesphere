import "fake-indexeddb/auto";

import { render as renderComponent, screen } from "@testing-library/react";
import { IDBFactory } from "fake-indexeddb";
import type { ReactElement } from "react";
import { beforeEach, describe, expect, it, vi, type Mock } from "vitest";

import { apiGet } from "../api/client";
import type { CrewPosition, Game } from "../api/types";
import { TeamLogosProvider } from "../app/teamLogos";
import { getDeviceId } from "../device";
import { resetSnapshotStore } from "../offline/snapshot";
import GameSetupScreen from "./GameSetup";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return {
    ...actual,
    apiGet: vi.fn(),
  };
});

vi.mock("../device", () => ({
  getDeviceId: vi.fn(() => "device-1"),
}));

const apiGetMock = apiGet as unknown as Mock;
const getDeviceIdMock = getDeviceId as unknown as Mock;

const GAME: Game = {
  id: 42,
  scheduled: "13:30:00",
  field: 2,
  officials: "Crew Rhein",
  officialsId: 7,
  stage: "Vorrunde",
  standing: "",
  home: "Ravens",
  away: null,
  points_home: null,
  points_away: null,
  status: "Geplant",
  id_home: "11",
  id_away: "12",
  passcheck: true,
};

/** Two of the built-in slots a league without configuration answers. */
const POSITIONS: CrewPosition[] = [
  {
    position: "Scorecard Judge",
    label: "Scorecard Judge",
    order: 1,
    required: false,
  },
  { position: "Referee", label: "Schiedsrichter", order: 2, required: true },
];

/** The header reads the team directory from the provider; none here. */
function render(ui: ReactElement) {
  return renderComponent(
    <TeamLogosProvider logos={new Map()}>{ui}</TeamLogosProvider>,
  );
}

beforeEach(() => {
  // The screen preloads reads into IndexedDB; a fresh database per test keeps
  // one case's cache out of the next one.
  vi.stubGlobal("indexedDB", new IDBFactory());
  resetSnapshotStore();
  getDeviceIdMock.mockReset();
  getDeviceIdMock.mockReturnValue("device-1");
  apiGetMock.mockReset();
  apiGetMock.mockImplementation(async (path: string) => {
    switch (path) {
      case "/api/game/42/officials":
        return [];
      case "/api/officials/team/7/list?game=42":
        return [];
      case "/api/game/42/setup":
        return {};
      case "/api/officials/crew-positions/game/42":
        return POSITIONS;
      case "/api/game/42/roster":
        return [];
      default:
        throw new Error(`unexpected GET ${path}`);
    }
  });
});

describe("GameSetup — away team fallback", () => {
  it("falls back to the guest team label when the away name is unknown", async () => {
    render(<GameSetupScreen game={GAME} onStarted={vi.fn()} />);

    await screen.findByRole("group", { name: "Münzwurf gewonnen von" });

    expect(
      screen.getByText("Die Münzwahl hat das Gastteam – Gastteam."),
    ).toBeInTheDocument();
  });
});
