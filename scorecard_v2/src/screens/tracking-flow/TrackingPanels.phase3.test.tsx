import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import "fake-indexeddb/auto";

import type { GameRules } from "../../api/rules";
import type { Game, GameLog, GameLogTeam, GameSetup } from "../../api/types";
import { DEFAULT_GEOMETRY, firstAndTen } from "../../app/drive";
import { TeamLogosProvider } from "../../app/teamLogos";
import { takeOver } from "../../session/lock";
import type { SyncStatus } from "../../session/useSyncStatus";
import type { SheetState } from "./logic";
import { TrackingPanels, type TrackingPanelsProps } from "./TrackingPanels";

vi.mock("../../session/lock", async (original) => ({
  ...(await original<typeof import("../../session/lock")>()),
  takeOver: vi.fn(async () => undefined),
}));

const team = (id: number, name: string, score: number): GameLogTeam => ({
  id,
  name,
  score,
  firsthalf: { score: 0, entries: [] },
  secondhalf: { score: 0, entries: [] },
});

const makeLog = (): GameLog => ({
  gameId: 42,
  isFirstHalf: true,
  inPossession: "Ravens",
  events: [],
  home: team(11, "Ravens", 7),
  away: team(12, "Wolves", 0),
});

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
  status: "1. Halbzeit",
  id_home: "11",
  id_away: "12",
  passcheck: true,
};

const syncStatus = (overrides: Partial<SyncStatus> = {}): SyncStatus => ({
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
});

const setter = () => vi.fn();
const asyncFn = () => vi.fn(async () => undefined);

/** The panels' props as one flat bag: a test overrides any member by name. */
type FlatProps = TrackingPanelsProps["game"] &
  TrackingPanelsProps["log"] &
  TrackingPanelsProps["series"] &
  TrackingPanelsProps["pat"] &
  TrackingPanelsProps["clock"] &
  TrackingPanelsProps["dialogs"];

function baseProps(overrides: Partial<FlatProps> = {}): TrackingPanelsProps {
  const props: TrackingPanelsProps = {
    game: {
      game: GAME,
      onBack: undefined,
      onLogout: undefined,
      gamedayName: undefined,
      leagueLabel: undefined,
      staleSince: null,
      officials: null,
      officialsUnavailable: false,
      people: [],
      setup: null,
      rules: null,
      roster: [],
      posting: false,
      penaltyDisabled: false,
      composerDisabled: false,
      touchdownLabel: "Touchdown Ravens",
    },
    log: {
      status: syncStatus(),
      canRelease: false,
      log: makeLog(),
      officialLog: makeLog(),
      drained: false,
      possession: "Ravens",
      rows: [],
      possessionSide: "home",
      opponentSide: "away",
      possessionName: "Ravens",
      opponentName: "Wolves",
      possessionPending: false,
      readOnly: false,
      finished: false,
      possessionError: null,
      undoError: null,
      undoKey: null,
      geometry: DEFAULT_GEOMETRY,
      timeouts: [],
      unsportsmanlike: [],
      logTeamName: (t) => t.name ?? null,
      takePossession: asyncFn(),
      openEdit: setter(),
      submitEdit: asyncFn(),
      undo: asyncFn(),
    },
    series: {
      quickError: null,
      confirmation: null,
      quick: null,
      armed: null,
      recentJerseys: [],
      sheet: null,
      sheetHistory: [],
      replacing: null,
      openSheet: setter(),
      closeSheet: setter(),
      backSheet: setter(),
      undoQuick: setter(),
      tapSeriesTile: setter(),
      submitPlay: asyncFn(),
      submitSeries: asyncFn(),
      pickFromSpielzug: setter(),
      takeTimeout: asyncFn(),
      arm: setter(),
    },
    pat: {
      patError: null,
      patSide: "home",
      patPlayers: [],
      patDefensePlayers: [],
      pendingPat: null,
      patTry: null,
      patMiss: null,
      patDefense: false,
      patDefenseJersey: null,
      patJersey: null,
      patQb: null,
      patBusy: false,
      patFirst: { current: null },
      answerPat: setter(),
      writePat: asyncFn(),
      writeDefensiveTry: asyncFn(),
      writeMissedPat: asyncFn(),
      patSideOf: () => "home",
      setPatDefense: setter(),
      setPatDefenseJersey: setter(),
      setPatTry: setter(),
      setPatError: setter(),
      setPatJersey: setter(),
      setPatQb: setter(),
      setPatMiss: setter(),
    },
    clock: {
      halftimePending: false,
      halftimeDisabled: false,
      finishBlocked: false,
      halftimeError: null,
      drive: firstAndTen(),
      trySpot: 5,
      half: 1,
      timeoutsPerHalf: 2,
      possessionTimeouts: null,
      touchdownGain: null,
      overtime: false,
      halftimeOpen: false,
      breakStartedAt: null,
      submit: asyncFn(),
      submitTouchdown: asyncFn(),
      startHalftime: setter(),
      startSecondHalf: setter(),
      openSinglePat: setter(),
      startOvertime: asyncFn(),
      finish: setter(),
      setHalftimeError: setter(),
      setHalftimeOpen: setter(),
    },
    dialogs: {
      editing: null,
      timeoutTeam: null,
      scoreOpen: false,
      setTimeoutTeam: setter(),
      onScore: vi.fn(),
      setScoreOpen: setter(),
      saveScore: asyncFn(),
      setEditing: setter(),
    },
  };
  // Each override lands in the one group that owns the member.
  for (const [key, value] of Object.entries(overrides)) {
    const group = Object.values(props).find((candidate) => key in candidate);
    if (group === undefined) {
      throw new Error(`no props group owns ${key}`);
    }
    (group as Record<string, unknown>)[key] = value;
  }
  return props;
}

function draw(overrides: Partial<FlatProps> = {}) {
  return render(
    <TeamLogosProvider logos={new Map()}>
      <TrackingPanels {...baseProps(overrides)} />
    </TeamLogosProvider>,
  );
}

describe("TrackingPanels (Phase 3 characterization)", () => {
  it("renders the empty-scoreboard shell with the action tiles", () => {
    const { container } = draw();
    expect(container.querySelector(".app-shell.tracking")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Touchdown Ravens/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Spielzug/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Spiel beenden/ })).toBeTruthy();
    expect(screen.getAllByText(/Einträge/)).toHaveLength(2);
  });

  it("opens the edit sheet without an opponent name", () => {
    draw({
      opponentName: null,
      editing: {
        key: "e1",
        teamLogId: 1,
        eventSeq: 1,
        groupSequence: 1,
        team: "Ravens",
        event: "Touchdown",
        player: null,
        input: null,
        half: 1,
        cop: false,
        isDeleted: false,
        time: "2026-11-05T10:00:00Z",
        payload: null,
      },
    });

    expect(screen.getByRole("dialog")).toBeTruthy();
  });

  it("renders the exact-score sheet for both halves and unknown names", () => {
    const log = makeLog();
    draw({
      scoreOpen: true,
      officialLog: {
        ...log,
        isFirstHalf: false,
        home: { ...log.home, name: null },
        away: { ...log.away, name: null },
      },
    });
    expect(screen.getByRole("dialog", { name: "Spielstand" })).toBeTruthy();
    cleanup();

    draw({ scoreOpen: true });
    expect(screen.getByRole("dialog", { name: "Spielstand" })).toBeTruthy();
  });

  it("shows the finished note instead of the finish button", () => {
    draw({ finished: true });
    expect(screen.getByRole("status")).toHaveTextContent(
      "Dieses Spiel ist beendet.",
    );
    expect(screen.queryByRole("button", { name: /Spiel beenden/ })).toBeNull();
  });

  it("puts the extra-point bar in the touchdown tile's place", () => {
    draw({ pendingPat: { team: "Ravens", jersey: 7 } });
    expect(screen.getByRole("group", { name: "Extrapunkt Ravens" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Touchdown/ })).toBeNull();
  });

  it("shows the saved strip with a one-tap undo", () => {
    const undoQuick = vi.fn();
    draw({ confirmation: "Gespeichert", quick: "first", undoQuick });
    const strip = screen.getByRole("status", { name: "Gespeichert" });
    expect(strip).toHaveTextContent("Rückgängig");
    strip.querySelector(".trackok-btn")?.dispatchEvent(
      new MouseEvent("click", { bubbles: true }),
    );
    expect(undoQuick).toHaveBeenCalledWith("first");
  });

  it("names stranded entries when the device lost its lock", () => {
    draw({
      status: syncStatus({ paused: "device", pending: 2 }),
      drained: false,
    });
    expect(screen.getByRole("status").textContent).toContain(
      "nicht im offiziellen Spielbericht",
    );
    cleanup();
  });

  it("opens the halftime confirmation sheet with the wired handlers", () => {
    const onStart = vi.fn();
    const onSecondHalf = vi.fn();
    const onClose = vi.fn();
    draw({
      halftimeOpen: true,
      startHalftime: onStart,
      startSecondHalf: onSecondHalf,
      setHalftimeOpen: onClose,
    });
    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveTextContent("Halbzeit");
    expect(dialog).toHaveTextContent("Ballbesitz");
    const start = screen.getByRole("button", { name: /Halbzeit starten/ });
    fireEvent.click(start);
    expect(onStart).toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: /Schließen/ }));
    expect(onClose).toHaveBeenCalledWith(false);
    cleanup();
  });
});

describe("TrackingPanels branch characterization (Phase 3)", () => {
  const PLAY: SheetState = { kind: "play", type: "run", result: "gain" };
  const row = {
    key: "r1",
    teamLogId: 1,
    eventSeq: 1,
    groupSequence: 0,
    team: "Ravens",
    event: "First Down",
    player: null,
    input: null,
    half: 1,
    cop: false,
    isDeleted: false,
    time: null,
    payload: null,
  } as NonNullable<FlatProps["editing"]>;

  it("renders a null drive spot without a spot suffix", () => {
    const { container } = draw({ drive: { ...firstAndTen(), ballOn: null } });
    const line = container.querySelector(".driveline");
    expect(line?.textContent).toBe("1st & M");
    expect(line?.textContent).not.toContain("·");
    cleanup();
    const spotted = draw({ drive: { ...firstAndTen(), ballOn: 5 } });
    expect(spotted.container.querySelector(".driveline")?.textContent).toBe(
      "1st & M · A5",
    );
  });

  it("shows every error, hint, armed and timeout-count state", () => {
    draw({ possessionError: "Kein Ballbesitz" });
    expect(screen.getByText("Kein Ballbesitz")).toBeTruthy();
    cleanup();
    draw({ possessionError: "Kein Ballbesitz", readOnly: true });
    expect(screen.queryByText("Kein Ballbesitz")).toBeNull();
    cleanup();
    draw({ possessionName: null });
    expect(screen.getByText("Ballbesitz wählen, um Einträge zu erfassen.")).toBeTruthy();
    cleanup();
    draw({ confirmation: "Gespeichert", pendingPat: { team: "Ravens", jersey: 7 } });
    expect(screen.queryByRole("status", { name: "Gespeichert" })).toBeNull();
    cleanup();
    draw({ confirmation: "Gespeichert", quick: null });
    expect(screen.getByRole("status", { name: "Gespeichert" })).toBeTruthy();
    cleanup();
    draw({ quickError: "nicht gespeichert" });
    expect(screen.getByText("nicht gespeichert")).toBeTruthy();
    cleanup();
    draw({ possessionSide: null });
    expect(screen.getByRole("region", { name: "Einträge" })).toBeTruthy();
    cleanup();
    draw({
      possessionTimeouts: { perHalf: 2, used: 1, remaining: 1, exhausted: false },
    });
    expect(document.querySelector(".actioncount")).toHaveTextContent("1/2");
    cleanup();
    draw({ armed: "first" });
    expect(screen.getByText("Nr. ergänzen")).toBeTruthy();
    cleanup();
    draw({ overtime: true });
    expect(screen.getByText("+1 XP")).toBeTruthy();
    cleanup();
    draw({ armed: "overtime" });
    expect(screen.getByText("Overtime starten")).toBeTruthy();
    expect(screen.getByText("Zum Bestätigen erneut tippen")).toBeTruthy();
    cleanup();
    const openSinglePat = vi.fn();
    draw({ overtime: true, openSinglePat });
    fireEvent.click(screen.getByText("+1 XP"));
    expect(openSinglePat).toHaveBeenCalled();
    cleanup();
    const startOvertime = vi.fn(async () => undefined);
    draw({ armed: "overtime", startOvertime });
    fireEvent.click(screen.getByText("Overtime starten"));
    expect(startOvertime).toHaveBeenCalled();
    cleanup();
    draw({ halftimePending: true });
    expect(screen.getByText("Halbzeit …")).toBeTruthy();
    cleanup();
    draw({ halftimeError: "zu früh" });
    expect(screen.getByText("zu früh")).toBeTruthy();
    cleanup();
    draw({ log: { ...makeLog(), isFirstHalf: false }, breakStartedAt: 1000 });
    expect(screen.getByText("Pause")).toBeTruthy();
    cleanup();
    draw({ log: { ...makeLog(), isFirstHalf: false } });
    expect(screen.queryByText("Pause")).toBeNull();
    cleanup();
    draw({ finishBlocked: true });
    expect(screen.getByText(/Extrapunkt nach dem Touchdown/)).toBeTruthy();
    cleanup();
  });

  it("renders the extra-point variants", () => {
    draw({ pendingPat: { team: "Ravens", jersey: null } });
    expect(screen.getByText(/ohne Nummer/)).toBeTruthy();
    cleanup();
    draw({
      pendingPat: { team: "Ravens", jersey: 7 },
      patTry: { team: "Ravens", points: 1, defaultJersey: null },
      patBusy: true,
      patError: "fehler",
    });
    expect(screen.getByText(/Speichern/)).toBeTruthy();
    cleanup();
    const setDefense = vi.fn();
    const setDefenseJersey = vi.fn();
    const setPatError = vi.fn();
    draw({
      pendingPat: { team: "Ravens", jersey: 7 },
      patTry: null,
      patDefense: false,
      setPatDefense: setDefense,
      setPatDefenseJersey: setDefenseJersey,
      setPatError: setPatError,
    });
    fireEvent.click(screen.getByText("Gegner +2"));
    expect(setDefense).toHaveBeenCalledWith(true);
    expect(setDefenseJersey).toHaveBeenCalledWith(null);
    expect(setPatError).toHaveBeenCalledWith(null);
    cleanup();
  });

  it("renders the PAT, missed-PAT, edit and sheet dialogs", () => {
    draw({ patTry: { team: "Ravens", points: 1, defaultJersey: null } });
    expect(screen.getByText("Wer hat den Extrapunkt verwandelt?")).toBeTruthy();
    cleanup();
    draw({ patTry: { team: "Ravens", points: 1, defaultJersey: 7 } });
    expect(screen.getByText(/vorausgewählt/)).toBeTruthy();
    cleanup();
    draw({ patDefense: true, opponentName: null });
    expect(screen.getByText(/Gegner erzielt/)).toBeTruthy();
    cleanup();
    draw({ patMiss: { team: "Ravens", defaultJersey: 7 }, patQb: 9 });
    expect(
      screen.getByRole("dialog", { name: "Extrapunkt Ravens · nicht verwandelt" }),
    ).toBeTruthy();
    cleanup();
    // The row's team decides the printed side label: the away team is named
    // as-is, a missing team falls back to the dash.
    for (const [team, label] of [
      ["Ravens", "Ravens"],
      ["Wolves", "Wolves"],
      [null, "–"],
    ] as const) {
      draw({ editing: { ...row, team } });
      expect(screen.getByRole("dialog", { name: "First Down ändern" })).toBeTruthy();
      expect(screen.getByText(`${label} · 1. Halbzeit`)).toBeTruthy();
      cleanup();
    }
  });

  // Each kind opens its own sheet: the dialog is named by that sheet's title.
  const SHEETS: [SheetState, string][] = [
    [PLAY, "Spielzug · Ravens"],
    [{ kind: "fieldpos" }, "Feldposition · Ravens"],
    [{ kind: "challenge" }, "Challenge · Ravens"],
    [{ kind: "touchdown" }, "Wer hat gepunktet?"],
    [{ kind: "series", mode: "first" }, "First Down"],
    [{ kind: "penalty" }, "Strafe"],
    [{ kind: "quarterback" }, "QB · Ravens"],
    [{ kind: "spielzug" }, "Spielzug"],
    [{ kind: "more", mode: "safety" }, "Safety"],
  ];

  it("renders every play sheet kind", () => {
    for (const [sheet, title] of SHEETS) {
      draw({ sheet, sheetHistory: [sheet], rules: null });
      const dialog = screen.getByRole("dialog", { name: title });
      // Sheets that back onto a previous sheet offer the header button.
      const back = dialog.querySelector(".sheetbackhead");
      if (back !== null) {
        expect(back).toHaveTextContent("Zurück");
      }
      cleanup();
    }
    draw({
      sheet: { kind: "series", mode: "interception" },
      replacing: row,
      opponentName: "Wolves",
      opponentSide: "away",
    });
    // Completing a one-tap interception keeps the replaced row's team (Ravens).
    expect(screen.getByRole("dialog", { name: "Interception" })).toHaveTextContent(
      "Ravens",
    );
    cleanup();
    draw({ sheet: PLAY, opponentName: null });
    expect(screen.queryByRole("dialog")).toBeNull();
    cleanup();
  });

  it("covers the remaining sheet fallbacks and history buttons", () => {
    const arm = vi.fn();
    draw({ arm });
    fireEvent.click(screen.getByText("Overtime"));
    expect(arm).toHaveBeenCalledWith("overtime");
    cleanup();

    draw({ patDefense: true, patBusy: true });
    expect(screen.getByText(/Speichern/)).toBeTruthy();
    cleanup();
    draw({
      patMiss: { team: "Ravens", defaultJersey: null },
      opponentName: undefined as unknown as string | null,
    });
    expect(
      screen.getByRole("dialog", { name: "Extrapunkt Ravens · nicht verwandelt" }),
    ).toBeTruthy();
    cleanup();

    // No history: the same sheets open without the header's back button.
    const kinds = ["play", "fieldpos", "challenge", "series", "penalty", "more"];
    for (const [sheet, title] of SHEETS.filter(([candidate]) =>
      kinds.includes(candidate.kind),
    )) {
      draw({
        sheet,
        opponentName: undefined as unknown as string | null,
        sheetHistory: [],
      });
      const dialog = screen.getByRole("dialog", { name: title });
      expect(dialog.querySelector(".sheetbackhead")).toBeNull();
      cleanup();
    }

    const backSheet = vi.fn();
    draw({
      sheet: { kind: "series", mode: "interception" },
      replacing: row,
      opponentName: "Wolves",
      opponentSide: "away",
      sheetHistory: [{ kind: "series", mode: "first" }],
      backSheet,
    });
    const interception = screen.getByRole("dialog", { name: "Interception" });
    fireEvent.click(interception.querySelector(".sheetbackhead") as Element);
    expect(backSheet).toHaveBeenCalled();
    cleanup();

    const logTeamName = (t: { name: string | null }) =>
      t.name === "Wolves" ? null : t.name;
    const scored = {
      ...makeLog(),
      away: team(12, "Wolves", 3),
      home: team(11, "Ravens", 7),
    };
    draw({ halftimeOpen: true, logTeamName, log: scored, officialLog: scored });
    // An unnamed away side falls back to "–" in the score line.
    expect(screen.getByRole("dialog", { name: "Halbzeit" })).toHaveTextContent(
      "7 : 3 · Ravens – –",
    );
    cleanup();

    draw({ halftimeOpen: true, logTeamName: () => null });
    expect(screen.getByRole("dialog", { name: "Halbzeit" })).toHaveTextContent(
      "7 : 0 · – – –",
    );
    cleanup();
  });

  it("renders halftime and timeout dialogs with both directions", async () => {
    // No second-half possession is known (no toss in the setup, no opponent),
    // so the sheet shows the single fallback direction: the opposite of the
    // first half's, or "–" without one.
    const directions: [string | undefined, string][] = [
      [undefined, "–"],
      ["Nord", "Süd"],
      ["Süd", "Nord"],
    ];
    for (const [direction, shown] of directions) {
      draw({
        halftimeOpen: true,
        opponentName: null,
        setup: { direction } as GameSetup,
        breakStartedAt: 1000,
        rules: { periods: { intermission_minutes: 5 } } as GameRules,
      });
      // DirectionText puts the arrow before "Nord" and after "Süd".
      expect(screen.getByLabelText("Spielrichtung 2. Halbzeit")).toHaveTextContent(
        new RegExp(`^Spielrichtung\\s*${shown}\\s*$`),
      );
      expect(screen.getByLabelText("Pause")).toHaveTextContent("5 Minuten");
      cleanup();
    }

    draw({ halftimeOpen: true, rules: null });
    expect(screen.getByLabelText("Pause")).toHaveTextContent("2 Minuten");
    cleanup();

    // Not the possessing team: the switch also offers the possessing team.
    draw({ timeoutTeam: "Wolves" });
    expect(screen.getByRole("dialog", { name: "Auszeit Wolves" })).toBeTruthy();
    expect(screen.getByRole("group", { name: "Auszeit für" })).toHaveTextContent(
      "WolvesRavens",
    );
    cleanup();

    // The possessing team: the switch offers the opponent, and the running
    // timeout uses the definition's length.
    const takeTimeout = vi.fn(async () => undefined);
    draw({
      timeoutTeam: "Ravens",
      takeTimeout,
      rules: { timeouts: { seconds: 45 } } as GameRules,
    });
    expect(screen.getByRole("group", { name: "Auszeit für" })).toHaveTextContent(
      "RavensWolves",
    );
    fireEvent.click(screen.getByRole("button", { name: "Auszeit nehmen" }));
    expect(await screen.findByText("Die Auszeit dauert 45 Sekunden.")).toBeTruthy();
    expect(takeTimeout).toHaveBeenCalledWith("Ravens", null);
    cleanup();

    draw({ timeoutTeam: "Ravens", takeTimeout: vi.fn(async () => undefined) });
    fireEvent.click(screen.getByRole("button", { name: "Auszeit nehmen" }));
    expect(await screen.findByText("Die Auszeit dauert 60 Sekunden.")).toBeTruthy();
    cleanup();
  });
});

/**
 * Every handler and flag the screen hands the panels reaches its own control.
 * Pins the wiring before the props are regrouped (N4 FE3): a handler routed
 * to the wrong group, or a flag read from the wrong one, fails here.
 */
describe("TrackingPanels prop wiring (N4 FE3 characterization)", () => {
  const ROW = {
    key: "w1",
    teamLogId: 1,
    eventSeq: 3,
    groupSequence: 0,
    team: "Ravens",
    event: "First Down",
    player: null,
    input: null,
    half: 1,
    cop: false,
    isDeleted: false,
    time: null,
    payload: null,
  } as NonNullable<FlatProps["editing"]>;
  const button = (name: string | RegExp) => screen.getByRole("button", { name });

  it("routes every action tile to its sheet or series handler", () => {
    const openSheet = vi.fn();
    const tapSeriesTile = vi.fn();
    const setTimeoutTeam = vi.fn();
    draw({ openSheet, tapSeriesTile, setTimeoutTeam });
    fireEvent.click(button("Feldposition"));
    fireEvent.click(button(/Touchdown Ravens/));
    fireEvent.click(button("Spielzug"));
    fireEvent.click(button("Strafe"));
    fireEvent.click(button("Spielzeit"));
    fireEvent.click(button("Safety"));
    expect(openSheet.mock.calls).toEqual([
      [{ kind: "fieldpos" }],
      [{ kind: "touchdown" }],
      [{ kind: "spielzug" }],
      [{ kind: "penalty" }],
      [{ kind: "series", mode: "time" }],
      [{ kind: "more", mode: "safety" }],
    ]);
    fireEvent.click(button("1st Down"));
    fireEvent.click(button("Turnover"));
    expect(tapSeriesTile.mock.calls).toEqual([
      ["first", true],
      ["turnover", true],
    ]);
    fireEvent.click(button("Auszeit"));
    expect(setTimeoutTeam).toHaveBeenCalledWith("Ravens");
  });

  it("disables the tiles by their own flags", () => {
    draw({ composerDisabled: true });
    for (const name of [
      /Touchdown Ravens/,
      "Spielzug",
      "Spielzeit",
      "Auszeit",
      "1st Down",
      "Turnover",
      "Safety",
      "Overtime",
    ]) {
      expect(button(name)).toBeDisabled();
    }
    expect(button("Strafe")).toBeEnabled();
    expect(button("Halbzeit")).toBeEnabled();
    cleanup();
    draw({ penaltyDisabled: true, halftimeDisabled: true });
    expect(button("Strafe")).toBeDisabled();
    expect(button("Halbzeit")).toBeDisabled();
    expect(button("Spielzug")).toBeEnabled();
    cleanup();
    draw({ readOnly: true });
    expect(button("Feldposition")).toBeDisabled();
    expect(button("Spiel beenden")).toBeDisabled();
    cleanup();
    draw({ touchdownLabel: "Touchdown ?" });
    expect(button(/Touchdown \?/)).toBeTruthy();
  });

  it("routes the board: possession, timeout and score correction", () => {
    const takePossession = vi.fn(async () => undefined);
    const setTimeoutTeam = vi.fn();
    const onScore = vi.fn();
    draw({ takePossession, setTimeoutTeam, onScore });
    fireEvent.click(button(/^Wolves, 0 Punkte/));
    expect(takePossession).toHaveBeenCalledWith("Wolves");
    fireEvent.click(button("Auszeit Wolves"));
    expect(setTimeoutTeam).toHaveBeenCalledWith("Wolves");
    fireEvent.click(button("Spielstand korrigieren"));
    expect(onScore).toHaveBeenCalled();
    cleanup();
    draw({ possessionPending: true });
    expect(button(/^Wolves, 0 Punkte/)).toBeDisabled();
    expect(button("Auszeit Wolves")).toBeDisabled();
    cleanup();
    draw({ posting: true });
    expect(button(/^Wolves, 0 Punkte/)).toBeEnabled();
    expect(button("Auszeit Wolves")).toBeDisabled();
  });

  it("routes the log's undo and edit to the row", () => {
    const undo = vi.fn(async () => undefined);
    const openEdit = vi.fn();
    draw({ rows: [ROW], undo, openEdit });
    fireEvent.click(button(/^Rückgängig:/));
    expect(undo).toHaveBeenCalledWith(ROW);
    fireEvent.click(button(/^Ändern:/));
    expect(openEdit).toHaveBeenCalledWith(ROW);
    cleanup();
    draw({ rows: [ROW], undoError: "nicht gelöscht" });
    expect(screen.getByText("nicht gelöscht")).toBeTruthy();
  });

  it("routes the extra-point answers and the game end", () => {
    const answerPat = vi.fn();
    draw({ pendingPat: { team: "Ravens", jersey: 7 }, answerPat });
    fireEvent.click(button("+1"));
    fireEvent.click(button("+2"));
    fireEvent.click(button("nicht verwandelt"));
    expect(answerPat.mock.calls).toEqual([[1], [2], [0]]);
    cleanup();
    draw({ pendingPat: { team: "Ravens", jersey: 7 }, patBusy: true });
    expect(button("+1")).toBeDisabled();
    expect(button("Gegner +2")).toBeDisabled();
    cleanup();
    const finish = vi.fn();
    const setHalftimeError = vi.fn();
    const setHalftimeOpen = vi.fn();
    draw({ finish, setHalftimeError, setHalftimeOpen });
    fireEvent.click(button("Spiel beenden"));
    expect(finish).toHaveBeenCalled();
    fireEvent.click(button("Halbzeit"));
    expect(setHalftimeError).toHaveBeenCalledWith(null);
    expect(setHalftimeOpen).toHaveBeenCalledWith(true);
    cleanup();
    const reopen = vi.fn();
    draw({
      log: { ...makeLog(), isFirstHalf: false },
      breakStartedAt: 1000,
      setHalftimeOpen: reopen,
    });
    fireEvent.click(button("Pause"));
    expect(reopen).toHaveBeenCalledWith(true);
  });

  it("routes the extra-point dialogs to their writers and resets", () => {
    const writePat = vi.fn(async () => undefined);
    const setPatTry = vi.fn();
    const setPatError = vi.fn();
    draw({
      patTry: { team: "Ravens", points: 1, defaultJersey: 7 },
      patJersey: 7,
      writePat,
      setPatTry,
      setPatError,
    });
    fireEvent.click(button("Speichern"));
    expect(writePat).toHaveBeenCalledWith(7);
    fireEvent.click(button("Zurück"));
    fireEvent.click(button("Schließen"));
    expect(setPatTry.mock.calls).toEqual([[null], [null]]);
    expect(setPatError.mock.calls).toEqual([[null], [null]]);
    cleanup();

    const writeDefensiveTry = vi.fn(async () => undefined);
    const setPatDefense = vi.fn();
    draw({
      patDefense: true,
      patDefenseJersey: 4,
      writeDefensiveTry,
      setPatDefense,
    });
    expect(screen.getByRole("dialog", { name: "Gegner +2 · Wolves" })).toBeTruthy();
    fireEvent.click(button("Speichern"));
    expect(writeDefensiveTry).toHaveBeenCalledWith(4);
    fireEvent.click(button("Zurück"));
    fireEvent.click(button("Schließen"));
    expect(setPatDefense.mock.calls).toEqual([[false], [false]]);
    cleanup();

    const setPatMiss = vi.fn();
    const patSideOf = vi.fn(() => "away" as const);
    draw({ patMiss: { team: "Wolves", defaultJersey: null }, setPatMiss, patSideOf });
    expect(patSideOf).toHaveBeenCalledWith("Wolves");
    fireEvent.click(button("Schließen"));
    expect(setPatMiss).toHaveBeenCalledWith(null);
  });

  it("routes the correction, score and timeout dialogs' close", () => {
    const setEditing = vi.fn();
    draw({ editing: ROW, setEditing });
    fireEvent.click(button("Schließen"));
    expect(setEditing).toHaveBeenCalledWith(null);
    cleanup();
    const setScoreOpen = vi.fn();
    draw({ scoreOpen: true, setScoreOpen });
    fireEvent.click(button("Schließen"));
    expect(setScoreOpen).toHaveBeenCalledWith(false);
    cleanup();
    const setTimeoutTeam = vi.fn();
    draw({ timeoutTeam: "Ravens", setTimeoutTeam });
    fireEvent.click(button("Schließen"));
    expect(setTimeoutTeam).toHaveBeenCalledWith(null);
  });

  it("routes the sheets' close and the Spielzug pick", () => {
    const closeSheet = vi.fn();
    const openSheet = vi.fn();
    draw({ sheet: { kind: "spielzug" }, closeSheet, openSheet });
    fireEvent.click(button("Schließen"));
    expect(closeSheet).toHaveBeenCalled();
    fireEvent.click(button(/Run/));
    expect(openSheet).toHaveBeenCalledWith(
      expect.objectContaining({ kind: "play", type: "run" }),
    );
  });

  it("routes the sync strip's resume and take-over to the session", async () => {
    const resume = vi.fn(async () => undefined);
    draw({ status: syncStatus({ paused: "device", resume }), canRelease: true });
    fireEvent.click(button("Erneut prüfen"));
    expect(resume).toHaveBeenCalledTimes(1);
    fireEvent.click(button("Spiel übernehmen"));
    fireEvent.click(button("Übernehmen"));
    await waitFor(() => expect(resume).toHaveBeenCalledTimes(2));
    expect(takeOver).toHaveBeenCalledWith(42);
  });
});
