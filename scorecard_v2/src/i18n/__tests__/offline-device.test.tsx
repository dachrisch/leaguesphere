import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { GameLog } from "../../api/types";
import RefusedWrites from "../../components/RefusedWrites";
import SnapshotHint from "../../components/SnapshotHint";
import StrandedEntries from "../../components/StrandedEntries";
import SyncBadge, {
  failedLabel,
  SyncDetails,
  syncLabel,
} from "../../components/SyncBadge";
import { opLabel } from "../../offline/opLabel";
import { refusalNotice, refusedGameLabel } from "../../offline/refusal";
import type { StoredOp } from "../../offline/types";
import type { SyncStatus } from "../../session/useSyncStatus";
import i18n from "../testConfig";

afterEach(async () => {
  await i18n.changeLanguage("de");
});

function op(overrides: Partial<StoredOp> = {}): StoredOp {
  return {
    id: "op-1",
    gameId: 42,
    kind: "event",
    payload: {},
    createdAt: 1,
    attempts: 0,
    deviceId: null,
    seq: 1,
    failed: false,
    failedReason: null,
    failedAt: null,
    ...overrides,
  };
}

function status(overrides: Partial<SyncStatus> = {}): SyncStatus {
  return {
    pending: 0,
    failed: 0,
    refused: 0,
    failedOps: [],
    refusedOps: [],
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

function log(home: number, away: number): GameLog {
  const team = (id: number, name: string, score: number) => ({
    id,
    name,
    score,
    firsthalf: { score, entries: [] },
    secondhalf: { score: 0, entries: [] },
  });
  return {
    gameId: 42,
    isFirstHalf: true,
    inPossession: "Ravens",
    events: [],
    home: team(1, "Ravens", home),
    away: team(2, "Wolves", away),
  };
}

describe("scorecard_v2 offline and device i18n", () => {
  it("marks a stored snapshot in English", async () => {
    await i18n.changeLanguage("en");

    render(
      <SnapshotHint updatedAt={new Date(2026, 9, 26, 9, 0, 0).getTime()} />,
    );

    expect(screen.getByText("Cached · 09:00")).toBeInTheDocument();
  });

  it("renders the sync chip and its details in English", async () => {
    await i18n.changeLanguage("en");

    render(
      <SyncBadge
        status={status({
          pending: 2,
          failed: 1,
          failedOps: [op({ failed: true, failedReason: null })],
        })}
      />,
    );

    expect(
      screen.getByRole("button", { name: /2 waiting · 1 rejected/ }),
    ).toBeInTheDocument();
    expect(screen.getByText("1 entry rejected")).toBeInTheDocument();
    expect(screen.getByText("Unknown error")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Discard" })).toBeInTheDocument();
  });

  it("explains a paused queue in English", async () => {
    await i18n.changeLanguage("en");

    render(
      <SyncDetails
        status={status({ paused: "auth", pending: 1, pendingOps: [op()] })}
      />,
    );

    expect(
      screen.getByText(
        "The session has expired. Sign in again, then sending resumes.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText("1 entry waits for sign-in"),
    ).toBeInTheDocument();
  });

  it("lists a refused write in English", async () => {
    await i18n.changeLanguage("en");

    render(
      <RefusedWrites
        status={status({
          refused: 1,
          refusedOps: [op({ refused: true, refusedAt: 5 })],
        })}
      />,
    );

    expect(
      screen.getByRole("region", { name: "Refused entries" }),
    ).toBeInTheDocument();
    expect(screen.getByText("1 entry refused")).toBeInTheDocument();
    expect(
      screen.getByText(/will not be sent again/),
    ).toBeInTheDocument();
    expect(screen.getByText(/Unknown reason/)).toBeInTheDocument();
    expect(screen.getByText("Export")).toBeInTheDocument();
  });

  it("counts the entries a read-only phone still holds", async () => {
    await i18n.changeLanguage("en");

    render(
      <StrandedEntries
        deviceLog={log(13, 0)}
        serverLog={log(7, 0)}
        status={status({
          paused: "device",
          pending: 2,
          pendingOps: [op(), op({ id: "op-2" })],
        })}
      />,
    );

    expect(screen.getByText("Show 2 entries")).toBeInTheDocument();
  });

  it("translates the exported label helpers too", async () => {
    await i18n.changeLanguage("en");

    expect(opLabel("possession")).toBe("Possession");
    expect(failedLabel(2)).toBe("2 entries rejected");
    expect(refusalNotice(3)).toBe("3 entries refused");
    expect(refusedGameLabel(op({ gameId: 9 }))).toBe("Game #9");
    expect(
      syncLabel({
        paused: "device",
        pending: 0,
        failed: 0,
        refused: 0,
        online: true,
      }),
    ).toBe("Read only");
    expect(
      syncLabel({
        paused: null,
        pending: 0,
        failed: 0,
        refused: 0,
        online: true,
      }),
    ).toBe("In sync");
  });
});
