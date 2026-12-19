import { useTranslation } from "react-i18next";

import type { GameLogEventInput, RosterPlayer } from "../../api/types";
import {
  DEFAULT_GEOMETRY,
  type DriveState,
  type Geometry,
} from "../../app/drive";
import Sheet from "./Sheet";
import { DefenderStep } from "./play/DefenderStep";
import { DistanceStep } from "./play/DistanceStep";
import {
  resultOptions,
  TITLES,
  type PlayResult,
  type PlayType,
} from "./play/events";
import { InterceptionStep } from "./play/InterceptionStep";
import { PlayerStep } from "./play/PlayerStep";
import { QuarterbackStep } from "./play/QuarterbackStep";
import { ResultStep } from "./play/ResultStep";
import { usePlaySheet } from "./play/usePlaySheet";

export {
  playEvent,
  playEvents,
  playInput,
  playName,
  resultOptions,
  resultRows,
  stepsFor,
  type PlayInterception,
  type PlayResult,
  type PlayType,
} from "./play/events";

/** The play's result text for the summary line under the progress dots. */
function resultLabel(type: PlayType, result: PlayResult): string {
  return (
    resultOptions(type).find((option) => option.value === result)?.label ??
    result
  );
}

interface PlaySheetProps {
  /** Possession team as the API knows it. */
  teamName: string;
  /** Side of the possession team, for the jersey lists. */
  side: RosterPlayer["side"];
  /** Both sides as loaded from the API, `null` while the request runs. */
  roster: RosterPlayer[] | null;
  /** The game's passcheck is confirmed: every jersey must be on the roster. */
  passcheck?: boolean;
  /** The other team's name, printed above its defence picker. */
  opponentName?: string;
  /** The last quarterback of this side, pre-selected on a pass. */
  lastQuarterback?: number | null;
  /** The series the play runs from, for the end spot and the preview. */
  drive?: DriveState | null;
  /** The field the preview calculates with. */
  geometry?: Geometry;
  /** Type preselected by the board tile that opened the wizard (L5). */
  initialType?: PlayType;
  /** Result preselected by an Interception tile (L5). */
  initialResult?: PlayResult;
  onSubmit: (events: GameLogEventInput[]) => Promise<void>;
  onClose: () => void;
  /**
   * Back to the popup that opened the wizard. Shown on the first step; a
   * later step's back stays in the wizard.
   */
  onBack?: () => void;
}

/**
 * The play-by-play entry as a wizard: **result → QB/receiver (or runner) →
 * tackler → field position**, each step only when it applies.
 *
 * The play **type** comes from the tile that opened the wizard (Pass or Run),
 * so there is no second type choice: a sack is a result of either type, and an
 * interception is a result of a pass. The numbers come first and the field
 * position last (scorer feedback,
 * 2026-11-17): the spot is what confirms the play, and its preview shows the
 * resulting down & distance right above the save button. The passer and the
 * receiver share one step (the same QB throws 95% of the passes); an
 * interception keeps the passer alone because the defender's details follow.
 * A defender's number on an incomplete pass is a deflection, on a complete one
 * a tackle — the old Deflection toggle is gone.
 * The distance can be typed as yards or as a **Feldposition** (A/B + yard
 * line), and the sheet previews the resulting down & distance from the same
 * `advance` the board uses. A touchdown prefills the distance to the goal line
 * and hides the loss switch; a safety prefills the run to the own goal line.
 *
 * An interception asks for the defender, where the ball was caught and how far
 * the return went — all in the throwing offence's orientation, before the field
 * turns. The sheet previews the new offence's spot and mirrors an optional
 * end-spot override only on save. Without a catch spot or override the next
 * series starts on the own 5 (touchback). A pick six has no dead-ball spot.
 */
export default function PlaySheet({
  teamName,
  side,
  roster,
  passcheck = false,
  opponentName,
  lastQuarterback = null,
  drive = null,
  geometry = DEFAULT_GEOMETRY,
  initialType = "pass",
  initialResult = "gain",
  onSubmit,
  onClose,
  onBack,
}: PlaySheetProps) {
  const { t } = useTranslation();
  const opponent = opponentName ?? t("ui:common.opponent");
  const play = usePlaySheet({
    roster,
    side,
    strict: passcheck,
    lastQuarterback,
    drive,
    geometry,
    initialType,
    initialResult,
    onSubmit,
    onClose,
  });
  const {
    type,
    result,
    index,
    steps,
    step,
    last,
    posting,
    error,
    stepReady,
    setStepIndex,
    save,
  } = play;

  const footer = (
    <div className="sheetfootrow">
      {index === 0 ? null : (
        <button
          className="sheetback"
          disabled={posting}
          onClick={() => setStepIndex(index - 1)}
          type="button"
        >
          {t("ui:playShell.back")}
        </button>
      )}
      {last ? (
        <button
          className="startbtn"
          disabled={posting || !stepReady}
          onClick={() => void save()}
          type="button"
        >
          {posting ? t("ui:playShell.saving") : t("ui:playShell.save")}
        </button>
      ) : (
        <button
          className="startbtn"
          disabled={!stepReady}
          onClick={() => setStepIndex(index + 1)}
          type="button"
        >
          {t("ui:playShell.next")}
        </button>
      )}
    </div>
  );

  return (
    <Sheet
      busy={posting}
      error={error}
      footer={footer}
      onBack={index === 0 ? onBack : undefined}
      onClose={onClose}
      title={t("ui:playShell.title", { team: teamName })}
    >
      <p className="sheetnote">
        {t("ui:playShell.step", {
          index: index + 1,
          total: steps.length,
          type: TITLES[type],
          result: resultLabel(type, result),
        })}
      </p>

      {step === "result" ? (
        <ResultStep play={play} />
      ) : null}

      {step === "distance" ? (
        <DistanceStep play={play} />
      ) : null}

      {step === "qb" || step === "qbplayer" ? (
        <QuarterbackStep play={play} />
      ) : null}

      {step === "qbplayer" || step === "player" ? (
        <PlayerStep play={play} />
      ) : null}

      {step === "defender" ? (
        <DefenderStep opponentName={opponent} play={play} />
      ) : null}

      {step === "interception" ? (
        <InterceptionStep
          opponentName={opponent}
          play={play}
          teamName={teamName}
        />
      ) : null}
    </Sheet>
  );
}
