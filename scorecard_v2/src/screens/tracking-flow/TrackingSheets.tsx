import { useTranslation } from "react-i18next";

import { readQuarterback, setQuarterback } from "../../app/quarterback";
import { timeoutBudget } from "../../app/timeouts";
import { directionFromWire } from "../../components/DirectionText";
import JerseyPicker, { jerseyAllowed } from "../../components/JerseyPicker";
import QuarterbackPick from "../../components/QuarterbackPick";
import ChallengeSheet from "../../components/sheets/ChallengeSheet";
import EditSheet from "../../components/sheets/EditSheet";
import FieldPositionSheet from "../../components/sheets/FieldPositionSheet";
import HalftimeSheet from "../../components/sheets/HalftimeSheet";
import MissedPatSheet from "../../components/sheets/MissedPatSheet";
import MoreSheet from "../../components/sheets/MoreSheet";
import PenaltySheet from "../../components/sheets/PenaltySheet";
import PlaySheet from "../../components/sheets/PlaySheet";
import ScoreSheet from "../../components/sheets/ScoreSheet";
import QuarterbackSheet from "../../components/sheets/QuarterbackSheet";
import SeriesSheet from "../../components/sheets/SeriesSheet";
import Sheet from "../../components/sheets/Sheet";
import SpielzugSheet from "../../components/sheets/SpielzugSheet";
import TimeoutSheet from "../../components/sheets/TimeoutSheet";
import TouchdownSheet from "../../components/sheets/TouchdownSheet";
import { secondHalfPossession } from "./logic";
import type { TrackingPanelsProps } from "./TrackingPanels";

/**
 * The tracking screen's dialogs and sheets (PAT try/defense/miss, correction,
 * the action sheets, halftime and timeout), split out of `TrackingPanels` so
 * neither file passes the ~900-line exit. The JSX is the panel's former
 * overlay block, moved verbatim; `TrackingPanels` renders it at the same spot
 * inside the app shell, so the DOM is unchanged.
 */
export type TrackingSheetsProps = TrackingPanelsProps;

export function TrackingSheets(props: TrackingSheetsProps) {
  const { t } = useTranslation();
  const {
    game,
    setup,
    rules,
    roster,
    composerDisabled,
  } = props.game;
  const {
    log,
    officialLog,
    rows,
    possessionSide,
    opponentSide,
    possessionName,
    opponentName,
    readOnly,
    geometry,
    timeouts,
    unsportsmanlike,
    logTeamName,
    submitEdit,
  } = props.log;
  const {
    recentJerseys,
    sheet,
    sheetHistory,
    replacing,
    openSheet,
    closeSheet,
    backSheet,
    submitPlay,
    submitSeries,
    pickFromSpielzug,
    takeTimeout,
  } = props.series;
  const strict = game.passcheck === true;
  const {
    patError,
    patSide,
    patPlayers,
    patDefensePlayers,
    patTry,
    patMiss,
    patDefense,
    patDefenseJersey,
    patJersey,
    patQb,
    patBusy,
    writePat,
    writeDefensiveTry,
    writeMissedPat,
    patSideOf,
    setPatDefense,
    setPatDefenseJersey,
    setPatTry,
    setPatError,
    setPatJersey,
    setPatQb,
    setPatMiss,
  } = props.pat;
  const patJerseyInvalid =
    strict &&
    patJersey !== null &&
    !jerseyAllowed(patPlayers, patJersey, true);
  const patQbInvalid =
    strict && patQb !== null && !jerseyAllowed(patPlayers, patQb, true);
  const patDefenseJerseyInvalid =
    strict &&
    patDefenseJersey !== null &&
    !jerseyAllowed(patDefensePlayers, patDefenseJersey, true);
  const {
    halftimePending,
    halftimeDisabled,
    halftimeError,
    drive,
    half,
    timeoutsPerHalf,
    touchdownGain,
    halftimeOpen,
    breakStartedAt,
    submit,
    submitTouchdown,
    startHalftime,
    startSecondHalf,
    setHalftimeOpen,
  } = props.clock;
  const {
    editing,
    timeoutTeam,
    scoreOpen,
    setTimeoutTeam,
    setScoreOpen,
    saveScore,
    setEditing,
  } = props.dialogs;
  return (
    <>
      {patTry !== null ? (
        <Sheet
          busy={patBusy}
          error={patError}
          footer={
            <button
              className="startbtn"
              disabled={patBusy || readOnly || patJerseyInvalid || patQbInvalid}
              onClick={() => {
                void writePat(patJersey);
              }}
              type="button"
            >
              {patBusy
                ? t("ui:trackingSheets.saving")
                : t("ui:trackingSheets.save")}
            </button>
          }
          onBack={() => {
            setPatTry(null);
            setPatError(null);
          }}
          onClose={() => {
            setPatTry(null);
            setPatError(null);
          }}
          title={t("ui:trackingSheets.patTitle", { team: patTry.team })}
        >
          <p className="sheetnote">
            {patTry.defaultJersey === null
              ? t("ui:trackingSheets.patQuestion")
              : t("ui:trackingSheets.patQuestionDefault", {
                  jersey: patTry.defaultJersey,
                })}
          </p>
          <JerseyPicker
            disabled={patBusy || readOnly}
            groupLabel={t("ui:trackingSheets.patGroup")}
            label={t("ui:jersey.label")}
            onChange={setPatJersey}
            optionalLabel={t("ui:jersey.withoutNumber")}
            players={patPlayers}
            strict={strict}
            value={patJersey}
          />
          <h3 className="sheetsection">{t("ui:play.quarterback.title")}</h3>
          <QuarterbackPick
            disabled={patBusy || readOnly}
            onChange={setPatQb}
            roster={roster}
            side={patSide}
            strict={strict}
            value={patQb}
          />
        </Sheet>
      ) : null}

      {patDefense ? (
        <Sheet
          busy={patBusy}
          error={patError}
          footer={
            <button
              className="startbtn"
              disabled={patBusy || readOnly || patDefenseJerseyInvalid}
              onClick={() => {
                void writeDefensiveTry(patDefenseJersey);
              }}
              type="button"
            >
              {patBusy
                ? t("ui:trackingSheets.saving")
                : t("ui:trackingSheets.save")}
            </button>
          }
          onBack={() => {
            setPatDefense(false);
            setPatError(null);
          }}
          onClose={() => {
            setPatDefense(false);
            setPatError(null);
          }}
          title={t("ui:trackingSheets.defenseTitle", {
            team: opponentName ?? t("ui:common.opponent"),
          })}
        >
          <p className="sheetnote">
            {t("ui:trackingSheets.defenseNote", {
              team: opponentName ?? t("ui:common.opponent"),
            })}
          </p>
          <JerseyPicker
            disabled={patBusy || readOnly}
            groupLabel={t("ui:trackingSheets.defenseGroup")}
            label={t("ui:jersey.label")}
            onChange={setPatDefenseJersey}
            optionalLabel={t("ui:jersey.withoutNumber")}
            players={patDefensePlayers}
            strict={strict}
            value={patDefenseJersey}
          />
        </Sheet>
      ) : null}

      {patMiss !== null ? (
        <MissedPatSheet
          initialJersey={patMiss.defaultJersey}
          lastQuarterback={patQb}
          onBack={() => setPatMiss(null)}
          onClose={() => setPatMiss(null)}
          onSubmit={writeMissedPat}
          opponentName={opponentName ?? t("ui:common.opponent")}
          roster={roster}
          strict={strict}
          side={patSideOf(patMiss.team)}
          teamName={patMiss.team}
        />
      ) : null}

      {editing !== null ? (
        <EditSheet
          // A second edit of another row starts from that row, not the last one.
          key={editing.key}
          event={editing.event}
          half={editing.half}
          input={editing.input}
          jersey={editing.player}
          payload={editing.payload}
          onSubmit={submitEdit}
          onClose={() => setEditing(null)}
          opponentName={opponentName ?? t("ui:common.opponent")} // pragma: no branch -- a game always names both teams
          roster={roster}
          strict={strict}
          side={
            editing.team !== null && editing.team === log.away.name
              ? "away"
              : "home"
          }
          teamName={editing.team ?? "–"}
        />
      ) : null}

      {sheet !== null &&
      possessionSide !== null &&
      possessionName !== null &&
      (sheet.kind === "touchdown" ||
        sheet.kind === "series" ||
        sheet.kind === "quarterback" ||
        sheet.kind === "spielzug" ||
        opponentName !== null) ? (
        sheet.kind === "play" ? (
          <PlaySheet
            drive={drive}
            geometry={geometry}
            initialResult={sheet.result}
            initialType={sheet.type}
            lastQuarterback={readQuarterback(game.id, possessionSide)}
            onBack={sheetHistory.length > 0 ? backSheet : undefined}
            onClose={closeSheet}
            onSubmit={submitPlay}
            opponentName={opponentName ?? t("ui:common.opponent")}
            roster={roster}
            passcheck={strict}
            side={possessionSide}
            teamName={possessionName}
          />
        ) : sheet.kind === "fieldpos" ? (
          <FieldPositionSheet
            ballOn={drive.ballOn}
            down={drive.down}
            goal={drive.goal}
            onBack={sheetHistory.length > 0 ? backSheet : undefined}
            onClose={closeSheet}
            onSubmit={(event) => submit([event])}
            teamName={possessionName}
          />
        ) : sheet.kind === "challenge" ? (
          <ChallengeSheet
            onBack={sheetHistory.length > 0 ? backSheet : undefined}
            onClose={closeSheet}
            onSubmit={(event) => submit([event])}
            teamName={possessionName}
          />
        ) : sheet.kind === "touchdown" ? (
          <TouchdownSheet
            gain={touchdownGain}
            onClose={closeSheet}
            onSubmit={submitTouchdown}
            passcheck={game.passcheck === true}
            recent={recentJerseys}
            roster={roster}
            side={possessionSide}
            teamName={possessionName}
          />
        ) : sheet.kind === "series" ? (
          // Completing a one-tap interception: the defender already has the
          // ball, so the sheet sees the possession from before the tap.
          replacing !== null &&
          sheet.mode === "interception" &&
          opponentName !== null &&
          opponentSide !== null ? (
            <SeriesSheet
              key={sheet.mode}
              half={half}
              mode={sheet.mode}
              onBack={sheetHistory.length > 0 ? backSheet : undefined}
              onClose={closeSheet}
              onSubmit={submitSeries}
              opponentName={possessionName}
              perHalf={timeoutsPerHalf}
              roster={roster}
              strict={strict}
              side={opponentSide}
              teamName={opponentName}
              timeouts={timeouts}
            />
          ) : (
            <SeriesSheet
              key={sheet.mode}
              half={half}
              mode={sheet.mode}
              onBack={sheetHistory.length > 0 ? backSheet : undefined}
              onClose={closeSheet}
              onSubmit={submitSeries}
              opponentName={opponentName ?? "–"}
              perHalf={timeoutsPerHalf}
              roster={roster}
              strict={strict}
              side={possessionSide}
              teamName={possessionName}
              timeouts={timeouts}
            />
          )
        ) : sheet.kind === "penalty" ? (
          <PenaltySheet
            ballOn={drive.ballOn}
            history={unsportsmanlike}
            rules={rules}
            onClose={closeSheet}
            onSubmit={submit}
            opponentName={opponentName ?? ""}
            roster={roster}
            strict={strict}
            side={possessionSide}
            teamName={possessionName}
          />
        ) : sheet.kind === "quarterback" ? (
          <QuarterbackSheet
            onClose={closeSheet}
            onSubmit={(jersey) =>
              setQuarterback(game.id, possessionSide, jersey)
            }
            roster={roster}
            strict={strict}
            side={possessionSide}
            teamName={possessionName}
            value={readQuarterback(game.id, possessionSide)}
          />
        ) : sheet.kind === "spielzug" ? (
          <SpielzugSheet
            disabled={composerDisabled}
            onClose={closeSheet}
            onPick={pickFromSpielzug}
            onPlay={(type, result) =>
              openSheet({ kind: "play", type, result })
            }
          />
        ) : (
          <MoreSheet
            key={sheet.mode}
            mode={sheet.mode}
            onBack={sheetHistory.length > 0 ? backSheet : undefined}
            onClose={closeSheet}
            onSubmit={submit}
            opponentName={opponentName ?? ""}
            roster={roster}
            side={possessionSide}
            teamName={possessionName}
          />
        )
      ) : null}

      {halftimeOpen ? (
        <HalftimeSheet
          away={logTeamName(officialLog.away) ?? "–"}
          awayScore={officialLog.away.score}
          busy={halftimePending}
          direction={(() => {
            const first = directionFromWire(setup?.direction ?? undefined);
            return first === "Nord" ? "Süd" : first === "Süd" ? "Nord" : null;
          })()}
          disabled={halftimeDisabled}
          error={halftimeError}
          home={logTeamName(officialLog.home) ?? "–"}
          homeScore={officialLog.home.score}
          intermissionMinutes={
            rules?.periods?.intermission_minutes ?? 2
          }
          onClose={() => setHalftimeOpen(false)}
          onSecondHalf={startSecondHalf}
          onStart={() => void startHalftime()}
          possession={
            secondHalfPossession(
              setup,
              logTeamName(log.home),
              logTeamName(log.away),
            ) ?? opponentName
          }
          setup={setup}
          startedAt={breakStartedAt}
        />
      ) : null}

      {scoreOpen ? (
        <ScoreSheet
          away={{
            name: officialLog.away.name ?? t("ui:trackingSheets.awayFallback"), // pragma: no branch -- an open game names both teams
            score: officialLog.away.score,
            firsthalf: officialLog.away.firsthalf.score,
          }}
          half={officialLog.isFirstHalf ? 1 : 2} // pragma: no branch -- both halves are exercised by the score test
          home={{
            name: officialLog.home.name ?? t("ui:trackingSheets.homeFallback"), // pragma: no branch -- an open game names both teams
            score: officialLog.home.score,
            firsthalf: officialLog.home.firsthalf.score,
          }}
          onClose={() => setScoreOpen(false)}
          onSubmit={saveScore}
        />
      ) : null}

      {timeoutTeam !== null ? (
        <TimeoutSheet
          disabled={readOnly}
          half={half}
          key={timeoutTeam}
          onSubmit={(gameTime) => takeTimeout(timeoutTeam, gameTime)}
          onClose={() => setTimeoutTeam(null)}
          onTeam={(team) => setTimeoutTeam(team)}
          opponentName={
            timeoutTeam === possessionName ? opponentName : possessionName
          }
          perHalf={timeoutsPerHalf}
          seconds={rules?.timeouts?.seconds ?? 60}
          teamName={timeoutTeam}
          timeouts={timeouts}
          used={
            timeoutBudget(rows, timeoutTeam, half, timeoutsPerHalf).used
          }
        />
      ) : null}
    </>
  );
}
