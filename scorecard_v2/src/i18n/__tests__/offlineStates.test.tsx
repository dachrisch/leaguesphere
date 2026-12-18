import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import SyncBadge, {
  failedLabel,
  pauseReason,
  syncLabel,
} from "../../components/SyncBadge";
import { snapshotLabel } from "../../components/SnapshotHint";
import { opLabel } from "../../offline/opLabel";
import {
  refusalNotice,
  refusedGameLabel,
  refusalWhy,
} from "../../offline/refusal";
import type { StoredOp } from "../../offline/types";
import type { SyncStatus } from "../../session/useSyncStatus";
import i18n from "../testConfig";

afterEach(async () => {
  await i18n.changeLanguage("de");
});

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

function storedOp(overrides: Partial<StoredOp> = {}): StoredOp {
  return {
    id: "op-1",
    gameId: 9,
    kind: "event",
    payload: null,
    createdAt: 0,
    attempts: 0,
    seq: 1,
    failed: false,
    failedReason: null,
    failedAt: null,
    ...overrides,
  };
}

describe("offline and error states in English", () => {
  it("renders the sync badge in English", async () => {
    await i18n.changeLanguage("en");
    render(<SyncBadge status={status({ paused: "auth", pending: 2 })} />);

    expect(screen.getByText("Paused · sign-in")).toBeInTheDocument();
    expect(
      screen.getByText(
        "The session has expired. Please sign in again, then sending continues.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /try now/ }),
    ).toBeInTheDocument();
  });

  it("translates the sync labels", async () => {
    await i18n.changeLanguage("en");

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
        pending: 1,
        failed: 2,
        refused: 3,
        online: true,
      }),
    ).toBe("1 waiting · 2 rejected · 3 refused");
    expect(pauseReason("device")).toContain("another device");
    expect(failedLabel(2)).toBe("2 entries rejected");
  });

  it("translates the queued-op and refusal labels", async () => {
    await i18n.changeLanguage("en");

    expect(opLabel("event")).toBe("Entry");
    expect(opLabel("other" as Parameters<typeof opLabel>[0])).toBe("other");
    expect(refusalNotice(2)).toBe("2 entries refused");
    expect(refusalWhy()).toContain("will not be sent again");
    expect(refusedGameLabel(storedOp(), [])).toBe("Game #9");
  });

  it("translates the snapshot hint", async () => {
    await i18n.changeLanguage("en");

    expect(snapshotLabel(new Date(2026, 11, 18, 14, 5).getTime())).toBe(
      "Cached · 14:05",
    );
  });
});
