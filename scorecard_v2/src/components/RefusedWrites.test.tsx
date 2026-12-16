import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import RefusedWrites from "./RefusedWrites";
import type { StoredOp } from "../offline/types";
import type { SyncStatus } from "../session/useSyncStatus";

function op(overrides: Partial<StoredOp> = {}): StoredOp {
  return {
    id: "op-1",
    gameId: 42,
    kind: "event",
    payload: { events: [{ type: "score", code: "touchdown" }] },
    createdAt: 1,
    attempts: 1,
    deviceId: "device-a",
    seq: 1,
    failed: false,
    failedReason: null,
    failedAt: null,
    refused: true,
    refusedReason: "Keine Berechtigung für dieses Spiel.",
    refusedAt: 1_700_000_000_000,
    ...overrides,
  };
}

function status(overrides: Partial<SyncStatus> = {}): SyncStatus {
  return {
    pending: 0,
    failed: 0,
    refused: 1,
    failedOps: [],
    refusedOps: [op()],
    pendingOps: [],
    syncing: false,
    paused: null,
    online: true,
    resume: vi.fn(async () => undefined),
    retry: vi.fn(async () => undefined),
    drop: vi.fn(async () => undefined),
    refresh: vi.fn(),
    ...overrides,
  };
}

const games = [
  { id: 42, home: "Ravens", away: "Wolves" },
  { id: 7, home: null, away: "Bears" },
];

describe("RefusedWrites", () => {
  it("renders nothing while the queue holds no refusal", () => {
    const { container } = render(
      <RefusedWrites status={status({ refused: 0, refusedOps: [] })} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("shows each refusal with its game and the reason, never a retry", () => {
    render(
      <RefusedWrites games={games} league="Landesliga" status={status()} />,
    );

    const section = screen.getByRole("region", { name: "Verweigerte Einträge" });
    expect(section).toHaveTextContent("1 Eintrag verweigert");
    expect(section).toHaveTextContent("nicht erneut gesendet");
    expect(section).toHaveTextContent("Liga: Landesliga");
    expect(section).toHaveTextContent("Ravens – Wolves");
    expect(section).toHaveTextContent("Keine Berechtigung für dieses Spiel.");
    // A refusal is terminal: the official is never invited to send it again.
    expect(
      screen.queryByRole("button", { name: "Erneut versuchen" }),
    ).toBeNull();
  });

  it("names a game the list does not hold and omits an empty league", () => {
    render(
      <RefusedWrites
        games={games}
        league=""
        status={status({ refusedOps: [op({ gameId: 99 })] })}
      />,
    );

    const section = screen.getByRole("region", { name: "Verweigerte Einträge" });
    expect(section).toHaveTextContent("Spiel #99");
    expect(section).not.toHaveTextContent("Liga:");
  });

  it("says so when the server sent no reason", () => {
    render(
      <RefusedWrites
        games={games}
        status={status({ refusedOps: [op({ refusedReason: null })] })}
      />,
    );
    expect(screen.getByText(/Unbekannter Grund/)).toBeInTheDocument();
  });

  it("offers the access request of a refusal that named its right", () => {
    render(
      <RefusedWrites
        games={games}
        status={status({
          refusedOps: [
            op({ refusedAction: "game.score", refusedScope: "team:7" }),
          ],
        })}
      />,
    );
    expect(
      screen.getByRole("link", { name: "Zugang beantragen" }),
    ).toHaveAttribute("href", "/access/my/?action=game.score&scope=team%3A7");
  });

  it("offers no request for a refusal without the right", () => {
    render(<RefusedWrites games={games} status={status()} />);
    expect(
      screen.queryByRole("link", { name: "Zugang beantragen" }),
    ).toBeNull();
  });

  it("keeps the refusal for export, with game, reason and payload", () => {
    render(
      <RefusedWrites games={games} league="Landesliga" status={status()} />,
    );

    const export_ = screen.getByText(/Exportieren/);
    const text = export_.parentElement?.querySelector("pre")?.textContent ?? "";
    const rows = JSON.parse(text) as Record<string, unknown>[];
    expect(rows[0]).toMatchObject({
      gameId: 42,
      game: "Ravens – Wolves",
      league: "Landesliga",
      reason: "Keine Berechtigung für dieses Spiel.",
    });
    expect(rows[0].payload).toEqual({
      events: [{ type: "score", code: "touchdown" }],
    });
  });

  it("lets the official drop a refusal deliberately", async () => {
    const drop = vi.fn(async () => undefined);
    render(<RefusedWrites games={games} status={status({ drop })} />);

    await userEvent.click(screen.getByRole("button", { name: "Verwerfen" }));

    expect(drop).toHaveBeenCalledWith("op-1");
  });
});
