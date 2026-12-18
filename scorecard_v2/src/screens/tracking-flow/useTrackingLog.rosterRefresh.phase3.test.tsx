/**
 * The roster refresh of an open tracking screen (#3199).
 *
 * The gameday snapshot is the only source for jersey + surname, and a passcheck
 * can be corrected on another device while a game is running. The hook therefore
 * reloads the snapshot while it is mounted instead of trusting the first read
 * forever. Its own file keeps the characterization suite under the size budget.
 */

import { act, renderHook, waitFor } from "@testing-library/react";
import { useRef, useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type {
  Game,
  GameLog,
  GameSetup,
  Official,
  RosterPlayer,
  TeamOfficial,
} from "../../api/types";
import { useTrackingLog } from "./useTrackingLog";

const h = vi.hoisted(() => ({
  status: {
    pending: 0,
    failed: 0,
    refused: 0,
    failedOps: [],
    refusedOps: [],
    pendingOps: [],
    syncing: false,
    paused: null as string | null,
    online: true,
    resume: vi.fn(async () => undefined),
    retry: vi.fn(async () => undefined),
    drop: vi.fn(async () => undefined),
    refresh: vi.fn(),
  },
  paused: vi.fn(() => null),
  stranded: vi.fn(() => false),
  cachedGet: vi.fn((...args: unknown[]) => {
    void args;
    return Promise.resolve([] as unknown);
  }),
  cachedGetMeta: vi.fn((...args: unknown[]) => {
    void args;
    return Promise.resolve(null as unknown);
  }),
  readQuarterback: vi.fn((...args: unknown[]) => {
    void args;
    return null as unknown;
  }),
  rememberQuarterback: vi.fn(),
}));

vi.mock("../../session/useSyncStatus", () => ({
  useSyncStatus: vi.fn(() => h.status),
  pauseReason: h.paused,
}));
vi.mock("../../session/stranded", () => ({
  isStranded: h.stranded,
  strandedNotice: vi.fn(() => "gestrandet"),
}));
vi.mock("../../components/SyncBadge", async (importOriginal) => {
  const actual =
    await importOriginal<typeof import("../../components/SyncBadge")>();
  return { ...actual, pauseReason: h.paused };
});
vi.mock("../../app/sideline", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../app/sideline")>();
  return { ...actual, useWakeLock: vi.fn() };
});
vi.mock("../../session/runtime", () => ({
  getRuntime: vi.fn(() => ({ sync: { pause: vi.fn() } })),
}));
vi.mock("../../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/client")>();
  return { ...actual, apiGet: vi.fn(async () => ({})) };
});
vi.mock("../../offline/snapshot", () => ({
  cachedGet: h.cachedGet,
  cachedGetMeta: h.cachedGetMeta,
  snapshotKey: {
    penalties: () => "penalties",
    rules: () => "rules",
    roster: (id: number) => `roster-${id}`,
    setup: (id: number) => `setup-${id}`,
    log: (id: number) => `log-${id}`,
  },
}));
vi.mock("../../device", () => ({ getDeviceId: vi.fn(() => "dev-1") }));
vi.mock("../../app/quarterback", () => ({
  readQuarterback: h.readQuarterback,
  rememberQuarterback: h.rememberQuarterback,
}));
vi.mock("../../session/ids", () => ({ newOpId: vi.fn(() => "op-1") }));

const game = { id: 42, status: "1. Halbzeit" } as Game;

function makeLog(): GameLog {
  const side = (name: string) => ({
    id: 1,
    name,
    score: 0,
    firsthalf: { score: 0, entries: [] },
    secondhalf: { score: 0, entries: [] },
  });
  return {
    gameId: 42,
    isFirstHalf: true,
    inPossession: "Ravens",
    events: [],
    home: side("Ravens"),
    away: side("Wolves"),
  };
}

type Over = Parameters<typeof useTrackingLog>[0];

function useHarness() {
  const [session] = useState(() => {
    // useSyncExternalStore compares the snapshot by identity: one object.
    const log = makeLog();
    return {
      subscribe: vi.fn(() => () => undefined),
      getLog: vi.fn(() => log),
      getServerLog: vi.fn(() => log),
      refresh: vi.fn(async () => log),
      setPossession: vi.fn(async () => undefined),
      undo: vi.fn(async () => undefined),
      writeEvent: vi.fn(async () => undefined),
    };
  });
  const [rules, setRules] = useState<Over["rules"]>(null);
  const [roster, setRoster] = useState<RosterPlayer[] | null>(null);
  const [, setSetup] = useState<GameSetup | null>(null);
  const [, setOfficials] = useState<Official[] | null>([]);
  const [, setOfficialsUnavailable] = useState(false);
  const [, setPeople] = useState<TeamOfficial[]>([]);
  const [possession, setPossession] = useState<string | null>("Ravens");
  const [, setPossessionPending] = useState(false);
  const [, setPossessionError] = useState<string | null>(null);
  const [, setUndoKey] = useState<string | null>(null);
  const [, setUndoError] = useState<string | null>(null);
  const [editing, setEditing] = useState<Over["editing"]>(null);
  const [, setPosting] = useState(false);
  const setupLoadRef = useRef<Promise<GameSetup | null | undefined> | null>(
    Promise.resolve(null),
  );
  const possessionInFlightRef = useRef(false);
  const undoInFlightRef = useRef(false);
  const postInFlightRef = useRef(false);
  const [disarm] = useState(() => vi.fn());
  const [closePat] = useState(() => vi.fn());
  const [reopenPat] = useState(() => vi.fn());

  return {
    ...useTrackingLog({
      game,
      session: session as unknown as Over["session"],
      rules,
      setRules,
      setRoster,
      setSetup,
      setupLoadRef: setupLoadRef as unknown as Over["setupLoadRef"],
      setOfficials,
      setOfficialsUnavailable,
      setPeople,
      possession,
      setPossession,
      setPossessionPending,
      setPossessionError,
      setUndoKey,
      setUndoError,
      editing,
      setEditing,
      setPosting,
      halftimePending: false,
      pendingPat: null,
      closePat,
      reopenPat,
      possessionInFlightRef,
      undoInFlightRef,
      postInFlightRef,
      disarm,
    }),
    roster,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  h.cachedGet.mockImplementation(async () => []);
  h.cachedGetMeta.mockImplementation(async () => null);
  h.readQuarterback.mockImplementation(() => null);
});

describe("roster refresh", () => {
  it("reloads the roster when the screen becomes visible again", async () => {
    const first = [{ side: "home", jersey: 7, name: "Meier" }] as unknown;
    const second = [{ side: "home", jersey: 5, name: "Neu" }] as unknown;
    let answer: unknown = first;
    h.cachedGet.mockImplementation(async (key: unknown) =>
      key === "roster-42" ? answer : [],
    );
    const { result } = renderHook(() => useHarness());
    await waitFor(() => expect(result.current.roster).toEqual(first));
    // The passcheck was corrected on another device mid-game.
    answer = second;
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await waitFor(() => expect(result.current.roster).toEqual(second));
  });

  it("does not start a second load while one is in flight", async () => {
    let resolve: (value: unknown) => void = () => undefined;
    h.cachedGet.mockImplementation((key: unknown) =>
      key === "roster-42"
        ? new Promise((done) => {
            resolve = done;
          })
        : Promise.resolve([]),
    );
    renderHook(() => useHarness());
    document.dispatchEvent(new Event("visibilitychange"));
    expect(
      h.cachedGet.mock.calls.filter(([key]) => key === "roster-42"),
    ).toHaveLength(1);
    await act(async () => {
      resolve([]);
    });
  });

  it("ignores a visibility change while the page is hidden", async () => {
    h.cachedGet.mockImplementation(async (key: unknown) =>
      key === "roster-42" ? [] : [],
    );
    renderHook(() => useHarness());
    await waitFor(() =>
      expect(
        h.cachedGet.mock.calls.filter(([key]) => key === "roster-42").length,
      ).toBeGreaterThan(0),
    );
    h.cachedGet.mockClear();
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      get: () => "hidden",
    });
    document.dispatchEvent(new Event("visibilitychange"));
    expect(h.cachedGet).not.toHaveBeenCalled();
    // Drop the override so later tests see jsdom's default again.
    delete (document as unknown as { visibilityState?: unknown })
      .visibilityState;
  });

  it("turns a first failed read into an empty roster", async () => {
    h.cachedGet.mockImplementation(async () => {
      throw new Error("offline");
    });
    const { result } = renderHook(() => useHarness());
    await waitFor(() => expect(result.current.roster).toEqual([]));
  });

  it("keeps the last good roster when a refresh fails", async () => {
    const roster = [{ side: "home", jersey: 7, name: "Meier" }] as unknown;
    h.cachedGet.mockImplementation(async (key: unknown) => {
      if (key === "roster-42") {
        return roster;
      }
      return [];
    });
    const { result } = renderHook(() => useHarness());
    await waitFor(() => expect(result.current.roster).toEqual(roster));
    h.cachedGet.mockImplementation(async () => {
      throw new Error("offline");
    });
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    expect(result.current.roster).toEqual(roster);
  });
});
