import type {
  Dispatch,
  RefObject,
  SetStateAction,
} from "react";
import { useTranslation } from "react-i18next";
import { LABEL } from "../../app/vocabulary";

import type { GameRules } from "../../api/rules";
import type {
  Game,
  GameSetup,
  Official,
  RosterPlayer,
  TeamOfficial,
} from "../../api/types";
import { driveText, spotText } from "../../app/drive";
import { timeoutBudget, timeoutText } from "../../app/timeouts";
import AppHeader from "../../components/AppHeader";
import EventLog, { type LogRow } from "../../components/EventLog";
import ScoreHeader from "../../components/ScoreHeader";
import type { ScoreInput } from "../../api/score";
import GameInfo from "../../components/GameInfo";
import SnapshotHint from "../../components/SnapshotHint";
import SyncBadge, { SyncDetails } from "../../components/SyncBadge";
import {
  ArrowRight,
  Check,
  Clock,
  Flag,
  Football,
  Pause,
  Play,
  PlusCircle,
  Shield,
  Stopwatch,
  SwapArrows,
  User,
} from "../../components/icons";
import type { SeriesMode } from "../../components/sheets/SeriesSheet";
import { takeOver } from "../../session/lock";
import { SyncStrip } from "./SyncStrip";
import { TrackingSheets } from "./TrackingSheets";
import {
  trackingSubtitle,
  trackingTitle,
  type JerseyLater,
  type SheetState,
} from "./logic";
import type { usePatFlow } from "./usePatFlow";
import type { useSeriesTiles } from "./useSeriesTiles";
import type { useTrackingLog } from "./useTrackingLog";

type PatFlow = ReturnType<typeof usePatFlow>;
type Series = ReturnType<typeof useSeriesTiles>;
type Log = ReturnType<typeof useTrackingLog>;

/** The game and the screen's chrome: what does not change with an entry. */
export interface TrackingGameGroup {
  game: Game;
  onBack?: () => void;
  onLogout?: () => void;
  gamedayName?: string;
  leagueLabel?: string;
  staleSince?: number | null;
  officials: Official[] | null;
  officialsUnavailable: boolean;
  people: TeamOfficial[];
  setup: GameSetup | null;
  rules: GameRules | null;
  roster: RosterPlayer[] | null;
  posting: boolean;
  penaltyDisabled: boolean;
  composerDisabled: boolean;
  touchdownLabel: string;
}

/**
 * The log, the possession and the sync state (`useTrackingLog`), plus the
 * screen's possession and undo state that goes with them.
 */
export type TrackingLogGroup = Pick<
  Log,
  | "log"
  | "officialLog"
  | "rows"
  | "geometry"
  | "timeouts"
  | "unsportsmanlike"
  | "finished"
  | "status"
  | "readOnly"
  | "drained"
  | "canRelease"
  | "takePossession"
  | "undo"
  | "openEdit"
  | "submitEdit"
  | "logTeamName"
  | "possessionSide"
  | "opponentSide"
  | "possessionName"
  | "opponentName"
> & {
  possession: string | null;
  possessionPending: boolean;
  possessionError: string | null;
  undoKey: string | null;
  undoError: string | null;
};

/**
 * The sheets and the one-tap tiles (`useSeriesTiles`), plus the sheet stack,
 * the saved strip and the two-step buttons they drive.
 */
export type TrackingSeriesGroup = Pick<
  Series,
  | "openSheet"
  | "closeSheet"
  | "backSheet"
  | "undoQuick"
  | "tapSeriesTile"
  | "submitPlay"
  | "submitSeries"
  | "pickFromSpielzug"
  | "takeTimeout"
  | "recentJerseys"
> & {
  sheet: SheetState | null;
  sheetHistory: SheetState[];
  replacing: LogRow | null;
  confirmation: string | null;
  quick: SeriesMode | null;
  quickError: string | null;
  armed: JerseyLater | "overtime" | null;
  arm: (key: JerseyLater | "overtime") => void;
};

/** The extra point (`usePatFlow`'s try handlers) and the try's own state. */
export type TrackingPatGroup = Pick<
  PatFlow,
  | "patSide"
  | "patPlayers"
  | "patDefensePlayers"
  | "patSideOf"
  | "answerPat"
  | "writePat"
  | "writeDefensiveTry"
  | "writeMissedPat"
> & {
  pendingPat: {
    team: string;
    jersey: number | null;
    originId?: string;
    group?: number | null;
  } | null;
  patTry: {
    team: string;
    points: 1 | 2;
    defaultJersey: number | null;
  } | null;
  setPatTry: Dispatch<
    SetStateAction<{
      team: string;
      points: 1 | 2;
      defaultJersey: number | null;
    } | null>
  >;
  patMiss: { team: string; defaultJersey: number | null } | null;
  setPatMiss: Dispatch<
    SetStateAction<{ team: string; defaultJersey: number | null } | null>
  >;
  patDefense: boolean;
  setPatDefense: Dispatch<SetStateAction<boolean>>;
  patDefenseJersey: number | null;
  setPatDefenseJersey: Dispatch<SetStateAction<number | null>>;
  patJersey: number | null;
  setPatJersey: Dispatch<SetStateAction<number | null>>;
  patQb: number | null;
  setPatQb: Dispatch<SetStateAction<number | null>>;
  patBusy: boolean;
  patFirst: RefObject<HTMLButtonElement | null>;
  patError: string | null;
  setPatError: Dispatch<SetStateAction<string | null>>;
};

/**
 * The drive and the game clock (`usePatFlow`'s series, half-time, overtime
 * and finish handlers), plus the half-time dialog and the finish guard.
 */
export type TrackingClockGroup = Pick<
  PatFlow,
  | "drive"
  | "trySpot"
  | "half"
  | "timeoutsPerHalf"
  | "possessionTimeouts"
  | "overtime"
  | "touchdownGain"
  | "submit"
  | "submitTouchdown"
  | "startOvertime"
  | "openSinglePat"
  | "startHalftime"
  | "startSecondHalf"
  | "finish"
> & {
  halftimePending: boolean;
  halftimeDisabled: boolean;
  halftimeOpen: boolean;
  setHalftimeOpen: Dispatch<SetStateAction<boolean>>;
  halftimeError: string | null;
  setHalftimeError: Dispatch<SetStateAction<string | null>>;
  breakStartedAt: number | null;
  finishBlocked: boolean;
};

/** The correction, exact-score and timeout dialogs. */
export interface TrackingDialogsGroup {
  editing: LogRow | null;
  setEditing: Dispatch<SetStateAction<LogRow | null>>;
  timeoutTeam: string | null;
  setTimeoutTeam: Dispatch<SetStateAction<string | null>>;
  scoreOpen: boolean;
  setScoreOpen: Dispatch<SetStateAction<boolean>>;
  onScore: () => void;
  saveScore: (input: ScoreInput) => Promise<void>;
}

/**
 * Presentational shell for the tracking screen: the board, possession switch,
 * log, action tiles, composer and every dialog. All state and handlers come
 * from the caller, one group per concern; rendering is byte-identical to the
 * inline screen markup.
 */
export interface TrackingPanelsProps {
  game: TrackingGameGroup;
  log: TrackingLogGroup;
  series: TrackingSeriesGroup;
  pat: TrackingPatGroup;
  clock: TrackingClockGroup;
  dialogs: TrackingDialogsGroup;
}

export function TrackingPanels(props: TrackingPanelsProps) {
  const { t } = useTranslation();
  const {
    game,
    onBack,
    onLogout,
    gamedayName,
    leagueLabel,
    staleSince,
    officials,
    officialsUnavailable,
    people,
    setup,
    posting,
    penaltyDisabled,
    composerDisabled,
    touchdownLabel,
  } = props.game;
  const {
    status,
    canRelease,
    log,
    officialLog,
    drained,
    possession,
    rows,
    possessionSide,
    possessionName,
    possessionPending,
    readOnly,
    finished,
    possessionError,
    undoError,
    undoKey,
    geometry,
    logTeamName,
    takePossession,
    openEdit,
    undo,
  } = props.log;
  const {
    quickError,
    confirmation,
    quick,
    armed,
    openSheet,
    undoQuick,
    tapSeriesTile,
    arm,
  } = props.series;
  const {
    patError,
    pendingPat,
    patBusy,
    patFirst,
    answerPat,
    setPatDefense,
    setPatDefenseJersey,
    setPatError,
  } = props.pat;
  const {
    halftimePending,
    halftimeDisabled,
    finishBlocked,
    halftimeError,
    drive,
    trySpot,
    half,
    timeoutsPerHalf,
    possessionTimeouts,
    overtime,
    halftimeOpen,
    breakStartedAt,
    openSinglePat,
    startOvertime,
    finish,
    setHalftimeError,
    setHalftimeOpen,
  } = props.clock;
  const {
    setTimeoutTeam,
    onScore,
  } = props.dialogs;
  return (
    <div className="app-frame">
      <AppHeader
        inGame
        badge={
          <SyncBadge gameId={game.id} status={status} variant="inline" />
        }
        onBack={onBack}
        onLogout={onLogout}
        sub={trackingSubtitle(gamedayName, leagueLabel)}
        title={trackingTitle(game)}
      />
      <div className="app-shell tracking">
      <SyncDetails gameId={game.id} status={status} withReason={false} />
      <SnapshotHint updatedAt={staleSince} />
      <SyncStrip
        canRelease={canRelease}
        deviceLog={log}
        drained={drained}
        onResume={() => void status.resume()}
        onTakeOver={async () => {
          await takeOver(game.id);
          await status.resume();
        }}
        serverLog={officialLog}
        status={status}
      />
      <main
        aria-label={t("ui:trackingPanels.mainGroup")}
        className="tracking-layout"
      >
        <GameInfo
          game={game}
          log={log}
          officials={officials}
          officialsUnavailable={officialsUnavailable}
          people={people}
          setup={setup}
        />
        <div className="tracking-controls">
      <ScoreHeader
        away={officialLog.away}
        disabled={possessionPending || halftimePending || readOnly}
        home={officialLog.home}
        isFirstHalf={officialLog.isFirstHalf}
        overtime={overtime}
        onPossession={(team) => void takePossession(team)}
        onScore={onScore}
        onTimeout={(team) => setTimeoutTeam(team)}
        possession={possession}
        timeoutDisabled={
          posting ||
          possessionPending ||
          halftimePending ||
          finished ||
          readOnly
        }
        timeouts={(team) => {
          const name = logTeamName(team);
          return name === null
            ? null
            : timeoutBudget(rows, name, half, timeoutsPerHalf);
        }}
      />
      <div className="drivebar">
        <p aria-live="polite" className="driveline">
          {pendingPat === null
            ? `${driveText(drive)}${
                spotText(drive.ballOn, geometry) === null
                  ? ""
                  : ` · ${spotText(drive.ballOn, geometry)}`
              }`
            : // the try is its own down: from B5 (one point) or B10 (two),
              // moved by a penalty the log enforced during the try
              `${t("ui:drive.try")} · ${spotText(trySpot, geometry)}`}
        </p>
        <button
          className="driveset"
          disabled={readOnly || finished}
          onClick={() => openSheet({ kind: "fieldpos" })}
          type="button"
        >
          {LABEL.field_position}
        </button>
      </div>
      {possessionError === null || readOnly ? null : (
        <p className="trackerror" role="alert">
          {possessionError}
        </p>
      )}
      {finished ? (
        <p className="finishednote" role="status">
          {t("ui:setup.finished")}
        </p>
      ) : possessionName === null ? (
        <p className="trackhint">{t("ui:trackingPanels.pickPossession")}</p>
      ) : null}
        </div>
      {/* The log owns the free height; the saved strip takes its own line
          below the log instead of covering the newest rows. */}
      <div className="logwrap tracking-log">
        <EventLog
          away={logTeamName(log.away)}
          disabled={halftimePending || readOnly || finished}
          error={undoError}
          home={logTeamName(log.home)}
          onEdit={readOnly || finished ? undefined : openEdit}
          onUndo={(row) => void undo(row)}
          rows={rows}
          undoKey={undoKey}
        />
        {confirmation === null || pendingPat !== null ? null : (
          <div
            aria-label={t("ui:trackingPanels.savedGroup")}
            className="trackok"
            role="status"
          >
            <span className="trackok-text">{confirmation}</span>
            {quick === null ? null : (
              <span className="trackok-actions">
                <button
                  className="trackok-btn"
                  disabled={undoKey !== null}
                  onClick={() => undoQuick(quick)}
                  type="button"
                >
                  {t("ui:trackingPanels.undo")}
                </button>
              </span>
            )}
          </div>
        )}
        {quickError === null || readOnly ? null : (
          <p className="trackerror" role="alert">
            {quickError}
          </p>
        )}
      </div>
      <section
        aria-label={t("ui:trackingPanels.entriesGroup")}
        className={possessionSide === null ? "actions" : `actions ${possessionSide}`}
      >
        {/* The try comes before any other score: while its result is open,
            the extra point takes the touchdown button's place. */}
        {pendingPat !== null ? (
            <div
              aria-label={t("ui:trackingPanels.patbarGroup", {
                team: pendingPat.team,
              })}
              className="patbar"
              role="group"
            >
              <p className="patbar-q">
                {t("ui:trackingPanels.patbarQuestion", {
                  team: pendingPat.team,
                  jersey:
                    pendingPat.jersey === null
                      ? t("ui:trackingPanels.noNumber")
                      : `#${pendingPat.jersey}`,
                })}
              </p>
              <div className="patbar-opts">
                {(
                  [
                    [1, "+1"],
                    [2, "+2"],
                    [0, t("ui:trackingPanels.notConverted")],
                  ] as const
                ).map(([points, label]) => (
                  <button
                    aria-pressed={false}
                    className="choice choice-dark"
                    disabled={patBusy || readOnly}
                    key={label}
                    onClick={() => answerPat(points)}
                    ref={points === 1 ? patFirst : undefined}
                    type="button"
                  >
                    <span className={points === 0 ? "choice-label" : "choice-num"}>
                      {label}
                    </span>
                  </button>
                ))}
                <button
                  aria-pressed={false}
                  className="choice choice-dark"
                  disabled={patBusy || readOnly || possessionName === null}
                  onClick={() => {
                    setPatDefense(true);
                    setPatDefenseJersey(null);
                    setPatError(null);
                  }}
                  type="button"
                >
                  <span className="choice-label">
                    {t("ui:trackingPanels.opponentPlusTwo")}
                  </span>
                </button>
              </div>
              {patError === null ? null : (
                <p className="patbar-err" role="alert">
                  {patError}
                </p>
              )}
            </div>
        ) : (
          <button
            className={
              possessionSide === null ? "tdbtn" : `tdbtn ${possessionSide}`
            }
            disabled={composerDisabled}
            onClick={() => openSheet({ kind: "touchdown" })}
            type="button"
          >
            <Football className="tdbtn-icon" size={26} />
            <span className="tdbtn-label">{touchdownLabel}</span>
            <kbd aria-hidden="true" className="shortcut-hint" data-key="T" />
          </button>
        )}
        <div className="action-grid">
          <button
            className="action spielzug"
            disabled={composerDisabled}
            onClick={() => openSheet({ kind: "spielzug" })}
            type="button"
          >
            <Play className="action-icon" size={24} />
            <span>{t("ui:trackingPanels.spielzug")}</span>
            <kbd aria-hidden="true" className="shortcut-hint" data-key="S" />
          </button>
          <button
            className="action"
            disabled={penaltyDisabled}
            onClick={() => openSheet({ kind: "penalty" })}
            type="button"
          >
            <Flag className="action-icon" size={20} />
            <span>{LABEL.penalty}</span>
            <kbd aria-hidden="true" className="shortcut-hint" data-key="5" />
          </button>
          <button
            className="action"
            disabled={composerDisabled}
            onClick={() => openSheet({ kind: "series", mode: "time" })}
            type="button"
          >
            <Stopwatch className="action-icon" size={20} />
            <span>{LABEL.clock}</span>
            <kbd aria-hidden="true" className="shortcut-hint" data-key="6" />
          </button>
          <button
            className="action"
            disabled={composerDisabled}
            onClick={() => setTimeoutTeam(possessionName)}
            type="button"
          >
            <Clock className="action-icon" size={20} />
            <span>{LABEL.timeout}</span>
            {possessionTimeouts === null ? null : (
              <span aria-hidden="true" className="actioncount">
                {timeoutText(possessionTimeouts)}
              </span>
            )}
          </button>
          <button
            className={armed === "first" ? "action is-armed" : "action"}
            disabled={composerDisabled}
            onClick={() => tapSeriesTile("first", true)}
            type="button"
          >
            {armed === "first" ? (
              <User className="action-icon" size={20} />
            ) : (
              <ArrowRight className="action-icon" size={20} />
            )}
            <span>
              {armed === "first"
                ? t("ui:trackingPanels.addNumber")
                : t("ui:trackingPanels.firstDown")}
            </span>
            <kbd aria-hidden="true" className="shortcut-hint" data-key="8" />
          </button>
          <button
            className="action"
            disabled={composerDisabled}
            onClick={() => tapSeriesTile("turnover", true)}
            type="button"
          >
            <SwapArrows className="action-icon" size={20} />
            <span>{LABEL.turnover}</span>
            <kbd aria-hidden="true" className="shortcut-hint" data-key="9" />
          </button>
          <button
            className="action"
            disabled={composerDisabled}
            onClick={() => openSheet({ kind: "more", mode: "safety" })}
            type="button"
          >
            <Shield className="action-icon" size={20} />
            <span>{t("ui:trackingPanels.safety")}</span>
            <kbd aria-hidden="true" className="shortcut-hint" data-key="0" />
          </button>
          <button
            className={armed === "overtime" ? "action is-armed" : "action"}
            disabled={composerDisabled}
            onClick={() => {
              if (overtime) {
                openSinglePat();
              } else if (armed === "overtime") {
                void startOvertime();
              } else {
                arm("overtime");
              }
            }}
            type="button"
          >
            <PlusCircle className="action-icon" size={20} />
            <span>
              {overtime
                ? t("ui:trackingPanels.plusOneXp")
                : armed === "overtime"
                  ? t("ui:trackingPanels.startOvertime")
                  : LABEL.overtime}
            </span>
          </button>
        </div>
      </section>
        <div
          aria-label={t("ui:trackingPanels.endGroup")}
          className={
            possessionSide === null
              ? "tracking-end"
              : `tracking-end ${possessionSide}`
          }
          role="group"
        >
        {log.isFirstHalf && !finished ? (
        <section
          aria-label={t("ui:trackingPanels.halftime")}
          className="halfblock"
        >
          <button
            className="halfbtn"
            disabled={halftimeDisabled}
            onClick={() => {
              setHalftimeError(null);
              setHalftimeOpen(true);
            }}
            type="button"
          >
            <Pause size={18} />
            {halftimePending
              ? t("ui:trackingPanels.halftimeBusy")
              : t("ui:trackingPanels.halftime")}
          </button>
          {halftimeError === null || halftimeOpen ? null : (
            <p className="trackerror" role="alert">
              {halftimeError}
            </p>
          )}
        </section>
      ) : breakStartedAt !== null && !finished ? (
        // The break lives in its dialog; this only reopens it without putting
        // a second countdown next to "Spiel beenden".
        <section
          aria-label={t("ui:trackingPanels.halftimeBreak")}
          className="halfblock"
        >
          <button
            className="halfbtn"
            onClick={() => setHalftimeOpen(true)}
            type="button"
          >
            <Pause size={18} />
            {t("ui:trackingPanels.break")}
          </button>
        </section>
      ) : null}
      <footer className="trackfoot">
        {finished ? null : (
          <button
            className="startbtn"
            disabled={readOnly}
            onClick={finish}
            type="button"
          >
            <Check size={20} />
            {t("ui:trackingPanels.finish")}
          </button>
        )}
        {finishBlocked ? (
          <p className="trackerror" role="alert">
            {t("ui:trackingPanels.finishBlocked")}
          </p>
        ) : null}
      </footer>
        </div>
        <p aria-live="polite" className="sr-only">
          {armed === "overtime"
            ? t("ui:trackingPanels.confirmAgain")
            : ""}
        </p>
      </main>

      <TrackingSheets {...props} />
      </div>
    </div>
  );
}
