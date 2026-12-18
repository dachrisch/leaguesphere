import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { LABEL } from "../../../app/vocabulary";

import type { GameLogEventInput, RosterPlayer } from "../../../api/types";
import { jerseyAllowed } from "../../JerseyPicker";
import {
  advance,
  DEFAULT_GEOMETRY,
  driveSpotText,
  driveText,
  interceptionReturnSpot,
  isTurnoverOnDowns,
  mirror,
  type DriveState,
  type Geometry,
} from "../../../app/drive";
import { errorMessage } from "../errors";
import { spotValue } from "../FieldPositionSheet";
import { yardsRangeError, yardsValue } from "../yards";
import {
  playEvents,
  stepsFor,
  type PlayResult,
  type PlayType,
} from "./events";

/** `A12` / `B4,5` for a spot; the wizard's live preview uses `spotText`. */
function spotFrom(
  side: "A" | "B",
  raw: string,
  g: Geometry = DEFAULT_GEOMETRY,
): number | null {
  const distance = spotValue(raw);
  if (distance === null || distance < 0 || distance > g.middle) {
    return null;
  }
  return side === "A" ? distance : g.fieldLength - distance;
}

/**
 * The half a spot is on, in the A/B language of the spot pickers.
 *
 * The wizard opens on the half the ball is on: past the middle is the
 * opponent's (B), everything before it — and the middle itself — the own (A).
 */
function halfOf(
  ballOn: number | null,
  g: Geometry = DEFAULT_GEOMETRY,
): "A" | "B" {
  return ballOn !== null && ballOn > g.middle ? "B" : "A";
}

/**
 * The play wizard's state: the answers, the step it is on, what the play
 * would do to the drive, and the save. The step components read it; the
 * sheet only frames them.
 */
export function usePlaySheet({
  roster,
  side,
  strict,
  lastQuarterback,
  drive,
  geometry,
  initialType,
  initialResult,
  onSubmit,
  onClose,
}: {
  roster: RosterPlayer[] | null;
  side: RosterPlayer["side"];
  /** The game's passcheck is confirmed: a jersey must be on the roster. */
  strict: boolean;
  lastQuarterback: number | null;
  drive: DriveState | null;
  geometry: Geometry;
  initialType: PlayType;
  initialResult: PlayResult;
  onSubmit: (events: GameLogEventInput[]) => Promise<void>;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  // The type is fixed by the tile that opened the wizard; the sheet only asks
  // for the result and its details. A sack is a result, not a second type.
  const type = initialType;
  const [result, setResult] = useState<PlayResult>(initialResult);
  const [stepIndex, setStepIndex] = useState(0);
  const [jersey, setJersey] = useState<number | null>(null);
  const [qb, setQb] = useState<number | null>(lastQuarterback);
  const [defender, setDefender] = useState<number | null>(null);
  const [yardsText, setYardsText] = useState("0");
  const [loss, setLoss] = useState(false);
  const [distanceMode, setDistanceMode] = useState<"yards" | "end">("yards");
  // Both spot pickers open on the half the ball is on: the operator only
  // confirms the line instead of also choosing the side (scorer feedback).
  const [endSide, setEndSide] = useState<"A" | "B">(() =>
    halfOf(drive?.ballOn ?? null, geometry),
  );
  const [endYards, setEndYards] = useState("");
  const [catchSide, setCatchSide] = useState<"A" | "B">(() =>
    halfOf(drive?.ballOn ?? null, geometry),
  );
  const [catchYards, setCatchYards] = useState("");
  // Where the play ends, from the intercepting team's view: it is the spot its
  // series starts from, so it is what the official enters first (field report
  // 2026-11-18: the catch spot alone left the next series guesswork).
  const [deadBallSide, setDeadBallSide] = useState<"A" | "B">("A");
  const [deadBallYards, setDeadBallYards] = useState("");
  const [returnYards, setReturnYards] = useState("");
  const [pickSix, setPickSix] = useState(false);
  const [posting, setPosting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Two synchronous taps must not both write a play.
  const saving = useRef(false);

  const players =
    roster === null ? [] : roster.filter((player) => player.side === side);
  const defenders =
    roster === null ? [] : roster.filter((player) => player.side !== side);
  const steps = stepsFor(type, result);
  const index = Math.min(stepIndex, steps.length - 1);
  const step = steps[index];
  const last = index === steps.length - 1;

  /**
   * A finished selection moves on by itself: tapping a result, a jersey or a
   * quarterback is the whole answer to its step. A typed field (and the
   * interception's spot) keeps the operator on the step, where "Weiter" is
   * the only way on.
   */
  const goNext = (): void => {
    if (!last) {
      setStepIndex(index + 1);
    }
  };

  const magnitude = Math.abs(yardsValue(yardsText) ?? 0);
  const endSpot = spotFrom(endSide, endYards, geometry);
  const typedSpot =
    distanceMode === "end" && endSpot !== null && drive?.ballOn != null
      ? endSpot - drive.ballOn
      : null;
  let playYards =
    typedSpot ?? (loss || type === "sack" || result === "sack" ? -magnitude : magnitude);
  if (result === "touchdown") {
    playYards = Math.abs(playYards);
  }
  if (result === "safety") {
    playYards = -Math.abs(playYards);
  }
  const catchSpot = spotFrom(catchSide, catchYards, geometry);
  const catchInvalid = catchYards.trim() !== "" && catchSpot === null;
  const deadBallSpot = spotFrom(deadBallSide, deadBallYards, geometry);
  const deadBallInvalid =
    deadBallYards.trim() !== "" && deadBallSpot === null;
  // Catch + return are the pre-turnover inputs. An explicit end spot wins, but
  // it is entered in the same orientation and mirrored only on save (R 5-1-1).
  const derivedDeadBall = interceptionReturnSpot(
    catchSpot,
    yardsValue(returnYards),
    geometry,
  );
  // A pick six is a touchdown, not a spot: its ball is dead in the end zone.
  const deadBall = pickSix
    ? null
    : deadBallSpot === null
      ? derivedDeadBall
      : mirror(deadBallSpot, geometry);
  const distanceMissing =
    distanceMode === "end"
      ? endSpot === null || drive?.ballOn == null
      : yardsValue(yardsText) === null;
  // A typed distance has to fit the field: `advance` would clamp it silently.
  const distanceTooLong =
    distanceMode === "yards" && !distanceMissing
      ? yardsRangeError(playYards, {
          ballOn: drive?.ballOn ?? null,
          fieldLength: geometry.fieldLength,
        })
      : null;
  const qbMissing = type === "pass" && result !== "sack" && qb === null;

  const next = drive === null ? null : advance(drive, playYards, geometry);
  // A failed fourth down flips the ball; `advance` alone would show the new
  // series as if the offence still had it. Name the turnover instead.
  const turnoverOnDowns =
    drive !== null && isTurnoverOnDowns(drive, playYards, geometry);
  const preview =
    result === "touchdown"
      ? LABEL.touchdown
      : result === "safety"
        ? t("ui:play.preview.safety")
        : turnoverOnDowns
          ? t("ui:play.preview.turnoverOnDowns")
          : next === null
            ? null
            : `${driveText(next)}${driveSpotText(next, geometry)}`;

  const stepReady =
    step === "distance"
      ? !distanceMissing && distanceTooLong === null
      : step === "qb" || step === "qbplayer"
        ? !qbMissing &&
          (qb === null || jerseyAllowed(players, qb, strict)) &&
          (jersey === null || jerseyAllowed(players, jersey, strict))
        : step === "player"
          ? jersey === null || jerseyAllowed(players, jersey, strict)
          : step === "defender"
            ? defender === null || jerseyAllowed(defenders, defender, strict)
            : step === "interception"
              ? (!catchInvalid &&
                  !deadBallInvalid &&
                  (defender === null || jerseyAllowed(defenders, defender, strict)))
              : true;

  const chooseResult = (option: PlayResult): void => {
    setResult(option);
    setLoss(false);
    if (option === "touchdown" && drive?.ballOn != null) {
      // The distance to the goal line is the play's gain (T5).
      setDistanceMode("yards");
      setYardsText(String(geometry.fieldLength - drive.ballOn));
    } else if (option === "safety" && drive?.ballOn != null) {
      setDistanceMode("yards");
      setYardsText(String(drive.ballOn));
    } else if (option === "gain" || option === "sack") {
      setYardsText("0");
    }
  };

  const changeYards = (raw: string): void => {
    if (raw.includes("-")) {
      setLoss(true);
    }
    setYardsText(raw.replace(/-/g, ""));
  };

  const save = async (): Promise<void> => {
    if (saving.current || !stepReady || posting) { // pragma: no branch -- the save button is disabled while a write is in flight
      return;
    }
    saving.current = true;
    setPosting(true);
    setError(null);
    try {
      const effectiveType: PlayType = result === "sack" ? "sack" : type;
      const interception =
        result === "interception"
          ? {
              deadBall,
              returnYards: pickSix ? null : yardsValue(returnYards),
              pickSix,
            }
          : null;
      await onSubmit(
        playEvents({
          type: effectiveType,
          complete: result !== "incomplete" && result !== "interception",
          yards: playYards,
          qb: effectiveType === "pass" ? qb : null,
          player: result === "interception" ? null : jersey,
          defender: effectiveType === "sack" ? null : defender,
          // Numbers first: an incomplete pass with a defender is a deflection,
          // a complete one is a tackle. There is no separate toggle any more.
          deflection:
            type === "pass" &&
            result === "incomplete" &&
            defender !== null,
          touchdown: result === "touchdown",
          safety: result === "safety",
          interception,
        }),
      );
      onClose();
    } catch (failure) {
      saving.current = false;
      setPosting(false);
      setError(
        errorMessage(failure, t("ui:play.saveError")),
      );
    }
  };

  return {
    type,
    result,
    setStepIndex,
    jersey,
    setJersey,
    qb,
    setQb,
    defender,
    setDefender,
    yardsText,
    loss,
    setLoss,
    distanceMode,
    setDistanceMode,
    endSide,
    setEndSide,
    endYards,
    setEndYards,
    catchSide,
    setCatchSide,
    catchYards,
    setCatchYards,
    deadBallSide,
    setDeadBallSide,
    deadBallYards,
    setDeadBallYards,
    returnYards,
    setReturnYards,
    pickSix,
    setPickSix,
    posting,
    error,
    players,
    defenders,
    steps,
    index,
    step,
    last,
    goNext,
    catchInvalid,
    deadBallInvalid,
    deadBall,
    distanceTooLong,
    qbMissing,
    preview,
    stepReady,
    chooseResult,
    changeYards,
    save,
    roster,
    side,
    strict,
    geometry,
  };
}

export type PlaySheetState = ReturnType<typeof usePlaySheet>;
