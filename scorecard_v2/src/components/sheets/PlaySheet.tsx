import { useRef, useState } from "react";

import type { GameLogEventInput, RosterPlayer } from "../../api/types";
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
  spotText,
} from "../../app/drive";
import JerseyPicker from "../JerseyPicker";
import QuarterbackPick from "../QuarterbackPick";
import { Check } from "../icons";
import { errorMessage } from "./errors";
import { interceptionEvent } from "./SeriesSheet";
import { spotValue } from "./FieldPositionSheet";
import Sheet from "./Sheet";
import { yardsRangeError, yardsText, yardsValue } from "./yards";

/** The three scrimmage plays the scorecard records. */
export type PlayType = "pass" | "run" | "sack";

/** What the play produced; the wizard's second step. */
export type PlayResult =
  | "gain"
  | "incomplete"
  | "sack"
  | "touchdown"
  | "safety"
  | "interception";

const TITLES: Record<PlayType, string> = {
  pass: "Pass",
  run: "Run",
  sack: "Sack",
};

/** The row name the event store projects for one play. */
export function playName(type: PlayType, complete: boolean): string {
  if (type === "pass") {
    return complete ? "Pass" : "Pass unvollständig";
  }
  return TITLES[type];
}

/**
 * The visible text of a play, built once here and sent as the event's `input`
 * so the optimistic row and the server's projection read the same.
 */
export function playInput({
  type,
  complete,
  yards,
  qb,
  defender = null,
  deflection = false,
}: {
  type: PlayType;
  complete: boolean;
  yards: number;
  qb: number | null;
  defender?: number | null;
  deflection?: boolean;
}): string {
  const parts: string[] = [];
  if (type === "sack") {
    parts.push(yardsText(yards, { loss: true }));
  } else if (type !== "pass" || complete) {
    parts.push(yardsText(yards));
  }
  if (type === "pass" && qb !== null) {
    parts.push(`QB #${qb}`);
  }
  if (defender !== null && type !== "sack") {
    parts.push(deflection ? `Deflection #${defender}` : `Tackle #${defender}`);
  }
  return parts.join(" · ");
}

/**
 * One play as the event store takes it.
 *
 * `player` is the jersey the play belongs to (receiver, runner, sacked
 * quarterback). `payload` carries the structured record for the statistics
 * that come later: `yards` **signed** (a sack is a loss), `qb` for a pass and
 * `complete` for a pass. `input` is the text the log and the ticker show.
 */
export function playEvent({
  type,
  complete,
  yards,
  qb,
  player,
  defender = null,
  deflection = false,
}: {
  type: PlayType;
  complete: boolean;
  yards: number;
  qb: number | null;
  player: number | null;
  defender?: number | null;
  deflection?: boolean;
}): GameLogEventInput {
  const payload: Record<string, unknown> = {
    yards: type === "sack" ? -Math.abs(yards) : yards,
  };
  if (type === "pass") {
    payload.complete = complete;
    if (qb !== null) {
      payload.qb = qb;
    }
  }
  if (defender !== null && type !== "sack") {
    // The defender is the *other* team's player; the play's `player` stays the
    // offense's. Both are jersey numbers, the side comes from the event.
    payload.defense = deflection
      ? { player: defender, deflection: true }
      : { player: defender };
  }
  const event: GameLogEventInput = {
    name: playName(type, complete),
    input: playInput({ type, complete, yards, qb, defender, deflection }),
    payload,
  };
  if (player !== null) {
    event.player = player;
  }
  return event;
}

/** An interception as the result of a play, with its return details. */
export interface PlayInterception {
  /** Where the return ended (own-goal-based 0–50), or `null` for a touchback. */
  deadBall: number | null;
  /** Return yards, statistics only. */
  returnYards: number | null;
  /** The defender carried it back for a touchdown. */
  pickSix: boolean;
}

/**
 * The events of one play: the play itself and, when it scored or changed
 * hands, its result row.
 *
 * The touchdown is the **result of the play entry**, not a separate step
 * (meeting 2026-11-05, 53:05). Both rows go in one submission, so they share
 * one `TeamLog.sequence`. A safety and an interception are credited to the
 * **defence**, so they carry `payload.defense: true`; the screen writes them
 * for the opponent (the play itself stays with the offence). A pick six adds
 * the defending team's touchdown.
 *
 * A touchdown counts without a number (IFAF R 8-1-1: the points are the
 * team's, the jersey is detail) — the row then simply names nobody.
 */
export function playEvents(options: {
  type: PlayType;
  complete: boolean;
  yards: number;
  qb: number | null;
  player: number | null;
  defender?: number | null;
  deflection?: boolean;
  touchdown?: boolean;
  safety?: boolean;
  interception?: PlayInterception | null;
}): GameLogEventInput[] {
  const play = playEvent(options);
  if (options.interception !== undefined && options.interception !== null) {
    const { deadBall, returnYards, pickSix } = options.interception;
    const interception = interceptionEvent(
      options.defender ?? null,
      deadBall,
      returnYards,
    );
    interception.payload = {
      ...(interception.payload ?? {}),
      defense: true,
    };
    const events = [play, interception];
    if (pickSix) {
      events.push({
        name: "Touchdown",
        ...(options.defender === null || options.defender === undefined
          ? {}
          : { player: options.defender }),
        payload: { defense: true },
      });
    }
    return events;
  }
  if (options.safety === true) {
    return [play, { name: "Safety (+2)", payload: { defense: true } }];
  }
  if (options.touchdown !== true) {
    return [play];
  }
  return [
    play,
    options.player === null
      ? { name: "Touchdown" }
      : { name: "Touchdown", player: options.player },
  ];
}

/** The results a play type can produce, in the wizard's order. */
export function resultOptions(type: PlayType): {
  value: PlayResult;
  label: string;
}[] {
  if (type === "pass") {
    return [
      { value: "gain", label: "Complete" },
      { value: "incomplete", label: "Incomplete" },
      { value: "sack", label: "Sack" },
      { value: "touchdown", label: "Touchdown" },
      { value: "safety", label: "Safety" },
      { value: "interception", label: "Interception" },
    ];
  }
  if (type === "run") {
    return [
      { value: "gain", label: "Raumgewinn" },
      { value: "sack", label: "Sack" },
      { value: "touchdown", label: "Touchdown" },
      { value: "safety", label: "Safety" },
    ];
  }
  return [
    { value: "gain", label: "Sack" },
    { value: "safety", label: "Safety" },
  ];
}

/**
 * The result step's rows: what the play was first, how it scored or ended
 * second (field report 2026-11-18). Six results in one grid made the operator
 * read every label; two short rows fit a phone and keep each tile a full touch
 * target. The scoring result spells out "Touchdown" instead of the scoreboard's
 * "TD": the field report 2026-12-01 read the abbreviation as a different play.
 */
export function resultRows(type: PlayType): {
  value: PlayResult;
  label: string;
}[][] {
  if (type === "pass") {
    return [
      [
        { value: "gain", label: "Complete" },
        { value: "incomplete", label: "Incomplete" },
        { value: "interception", label: "Interception" },
      ],
      [
        { value: "touchdown", label: "Touchdown" },
        { value: "safety", label: "Safety" },
        { value: "sack", label: "Sack" },
      ],
    ];
  }
  if (type === "run") {
    return [
      [
        { value: "gain", label: "Raumgewinn" },
        { value: "sack", label: "Sack" },
      ],
      [
        { value: "touchdown", label: "Touchdown" },
        { value: "safety", label: "Safety" },
      ],
    ];
  }
  return [
    [
      { value: "gain", label: "Sack" },
      { value: "safety", label: "Safety" },
    ],
  ];
}

/** One step of the wizard; sections that do not apply are skipped. */
type Step =
  | "result"
  | "distance"
  | "qb"
  | "qbplayer"
  | "player"
  | "defender"
  | "interception";

export function stepsFor(type: PlayType, result: PlayResult): Step[] {
  // The type is chosen by the tile that opened the wizard (Pass/Run), so the
  // first step is the result. A sack is one of those results, not a type.
  const steps: Step[] = ["result"];
  if (result === "sack") {
    // A sack is a loss behind the line; the sacked passer is the only jersey.
    steps.push("player", "distance");
    return steps;
  }
  if (result === "interception") {
    // The defender's sheet follows; the passer is the only jersey still asked.
    if (type === "pass") {
      steps.push("qb");
    }
    steps.push("interception");
    return steps;
  }
  if (type === "pass") {
    // The quarterback is the same person in 95% of the passes, so the passer
    // and the receiver share one step instead of a second "Weiter".
    steps.push("qbplayer");
    // A touchdown has no tackle to record: the receiver scored.
    if (result !== "touchdown") {
      steps.push("defender");
    }
  } else {
    steps.push("player");
    // A touchdown has no tackle to record: the runner scored.
    if (type !== "sack" && result !== "touchdown") {
      steps.push("defender");
    }
  }
  // The field position comes last (scorer feedback, 2026-11-17): the numbers
  // are typed first, the spot confirms the result — and the preview under it
  // shows the down & distance before the save.
  if (result === "gain" || result === "touchdown" || result === "safety") {
    steps.push("distance");
  }
  return steps;
}

/** The play's result text for the summary line under the progress dots. */
function resultLabel(type: PlayType, result: PlayResult): string {
  return (
    resultOptions(type).find((option) => option.value === result)?.label ??
    result
  );
}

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

interface PlaySheetProps {
  /** Possession team as the API knows it. */
  teamName: string;
  /** Side of the possession team, for the jersey lists. */
  side: RosterPlayer["side"];
  /** Both sides as loaded from the API, `null` while the request runs. */
  roster: RosterPlayer[] | null;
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
  opponentName = "Gegner",
  lastQuarterback = null,
  drive = null,
  geometry = DEFAULT_GEOMETRY,
  initialType = "pass",
  initialResult = "gain",
  onSubmit,
  onClose,
  onBack,
}: PlaySheetProps) {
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
      ? "Touchdown"
      : result === "safety"
        ? "Safety"
        : turnoverOnDowns
          ? "Turnover on downs"
          : next === null
            ? null
            : `${driveText(next)}${driveSpotText(next, geometry)}`;

  const stepReady =
    step === "distance"
      ? !distanceMissing && distanceTooLong === null
      : step === "qb" || step === "qbplayer"
        ? !qbMissing
        : step === "interception"
          ? !catchInvalid && !deadBallInvalid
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
        errorMessage(
          failure,
          "Der Spielzug konnte nicht gespeichert werden. Bitte erneut versuchen.",
        ),
      );
    }
  };

  const footer = (
    <div className="sheetfootrow">
      {index === 0 ? null : (
        <button
          className="sheetback"
          disabled={posting}
          onClick={() => setStepIndex(index - 1)}
          type="button"
        >
          Zurück
        </button>
      )}
      {last ? (
        <button
          className="startbtn"
          disabled={posting || !stepReady}
          onClick={() => void save()}
          type="button"
        >
          {posting ? "Speichern …" : "Spielzug speichern"}
        </button>
      ) : (
        <button
          className="startbtn"
          disabled={!stepReady}
          onClick={() => setStepIndex(index + 1)}
          type="button"
        >
          Weiter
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
      title={`Spielzug · ${teamName}`}
    >
      <p className="sheetnote">
        Schritt {index + 1} von {steps.length} · {TITLES[type]} ·{" "}
        {resultLabel(type, result)}
      </p>

      {step === "result" ? (
        <>
          <h3 className="sheetsection">Ergebnis</h3>
          <div aria-label="Ergebnis" className="segresults" role="group">
            {resultRows(type).map((row) => (
              <div
                className={row.length === 3 ? "seg seg-three" : "seg"}
                key={row.map((option) => option.value).join("-")}
              >
                {row.map((option) => (
                  <button
                    aria-pressed={result === option.value}
                    className={result === option.value ? "sel" : undefined}
                    disabled={posting}
                    key={option.value}
                    onClick={() => {
                      chooseResult(option.value);
                      goNext();
                    }}
                    type="button"
                  >
                    {option.label}
                  </button>
                ))}
              </div>
            ))}
          </div>
        </>
      ) : null}

      {step === "distance" ? (
        <>
          <h3 className="sheetsection">
            {result === "safety"
              ? "Raumverlust bis zur eigenen Endzone"
              : result === "touchdown"
                ? "Raumgewinn bis zur Endzone"
                : type === "sack" || result === "sack"
                  ? "Raumverlust"
                  : "Raumgewinn / Verlust"}
          </h3>
          <div aria-label="Distanz" className="seg" role="group">
            <button
              aria-pressed={distanceMode === "yards"}
              className={distanceMode === "yards" ? "sel" : undefined}
              disabled={posting}
              onClick={() => setDistanceMode("yards")}
              type="button"
            >
              Yards
            </button>
            <button
              aria-pressed={distanceMode === "end"}
              className={distanceMode === "end" ? "sel" : undefined}
              disabled={posting || result !== "gain"}
              onClick={() => setDistanceMode("end")}
              type="button"
            >
              Feldposition
            </button>
          </div>

          {distanceMode === "yards" ? (
            <>
              <div className="sheetfield">
                <label className="sheetlabel" htmlFor="play-yards">
                  {type === "sack" ||
                  result === "sack" ||
                  result === "safety"
                    ? "Raumverlust (Yards)"
                    : "Raumgewinn / Verlust (Yards)"}
                </label>
                <input
                  autoComplete="off"
                  className="sheetinput sheetinput-num"
                  disabled={posting}
                  id="play-yards"
                  inputMode="decimal"
                  onChange={(event) => changeYards(event.target.value)}
                  onFocus={(event) => event.target.select()}
                  pattern="[0-9.,]*"
                  type="text"
                  value={yardsText}
                />
              </div>
              {distanceTooLong === null ? null : (
                <p className="sheetwarn" role="alert">
                  {distanceTooLong}
                </p>
              )}
            </>
          ) : (
            <>
              <div aria-label="Feldhälfte" className="seg" role="group">
                <button
                  aria-pressed={endSide === "A"}
                  className={endSide === "A" ? "sel" : undefined}
                  disabled={posting}
                  onClick={() => setEndSide("A")}
                  type="button"
                >
                  A · eigene
                </button>
                <button
                  aria-pressed={endSide === "B"}
                  className={endSide === "B" ? "sel" : undefined}
                  disabled={posting}
                  onClick={() => setEndSide("B")}
                  type="button"
                >
                  B · gegnerische
                </button>
              </div>
              <div className="sheetfield">
                <label className="sheetlabel" htmlFor="play-end">
                  Feldposition (0–25)
                </label>
                <input
                  autoComplete="off"
                  className="sheetinput sheetinput-num"
                  disabled={posting}
                  id="play-end"
                  inputMode="decimal"
                  onChange={(event) => setEndYards(event.target.value)}
                  onFocus={(event) => event.target.select()}
                  pattern="[0-9.,]*"
                  type="text"
                  value={endYards}
                />
              </div>
            </>
          )}

          {result === "gain" && type !== "sack" ? (
            <div aria-label="Raumrichtung" className="seg" role="group">
              <button
                aria-pressed={!loss}
                className={!loss ? "sel" : undefined}
                disabled={posting}
                onClick={() => setLoss(false)}
                type="button"
              >
                Gewinn
              </button>
              <button
                aria-pressed={loss}
                className={loss ? "sel" : undefined}
                disabled={posting}
                onClick={() => setLoss(true)}
                type="button"
              >
                Verlust
              </button>
            </div>
          ) : null}

          {preview === null ? null : (
            <p aria-live="polite" className="playpreview" role="status">
              <Check size={18} />
              <span>{preview}</span>
            </p>
          )}
        </>
      ) : null}

      {step === "qb" || step === "qbplayer" ? (
        <>
          <h3 className="sheetsection">Quarterback</h3>
          <QuarterbackPick
            disabled={posting}
            onChange={setQb}
            onPick={step === "qb" ? goNext : undefined}
            roster={roster}
            side={side}
            value={qb}
          />
          {qbMissing ? (
            <p className="sheetwarn" role="alert">
              Bitte den Quarterback wählen.
            </p>
          ) : null}
        </>
      ) : null}

      {step === "qbplayer" || step === "player" ? (
        <>
          <h3 className="sheetsection">
            {type === "sack" || result === "sack"
              ? "Trikotnummer (Sack)"
              : step === "qbplayer"
                ? "Trikotnummer (Passempfänger, optional)"
                : "Trikotnummer (optional)"}
          </h3>
          <JerseyPicker
            disabled={posting}
            groupLabel="Trikotnummer"
            label="Trikot"
            onChange={setJersey}
            onPick={goNext}
            optionalLabel="Ohne Nummer"
            players={players}
            value={jersey}
          />
        </>
      ) : null}

      {step === "defender" ? (
        <>
          <h3 className="sheetsection">
            {type === "pass" && result === "incomplete"
              ? `Deflection ${opponentName} (optional)`
              : `Tackle ${opponentName} (optional)`}
          </h3>
          <JerseyPicker
            disabled={posting}
            groupLabel="Trikotnummer Defense"
            label="Defense"
            onChange={setDefender}
            onPick={goNext}
            optionalLabel="Ohne Nummer"
            players={defenders}
            value={defender}
          />
        </>
      ) : null}

      {step === "interception" ? (
        <>
          <h3 className="sheetsection">
            Trikotnummer Verteidiger (optional)
          </h3>
          <JerseyPicker
            disabled={posting}
            groupLabel="Trikotnummer Verteidiger"
            label="Defense"
            onChange={setDefender}
            optionalLabel="Ohne Nummer"
            players={defenders}
            value={defender}
          />
          <h3 className="sheetsection">
            Fangstelle und Return (Sicht {teamName})
          </h3>
          <p className="sheetnote">
            A ist die eigene Hälfte des werfenden Teams, B die angegriffene.
            Die App rechnet daraus aus, wo der neue Angriff startet.
          </p>
          <div aria-label="Feldhälfte" className="seg" role="group">
            <button
              aria-pressed={catchSide === "A"}
              className={catchSide === "A" ? "sel" : undefined}
              disabled={posting}
              onClick={() => setCatchSide("A")}
              type="button"
            >
              A · eigene
            </button>
            <button
              aria-pressed={catchSide === "B"}
              className={catchSide === "B" ? "sel" : undefined}
              disabled={posting}
              onClick={() => setCatchSide("B")}
              type="button"
            >
              B · gegnerische
            </button>
          </div>
          <div className="sheetfield">
            <label className="sheetlabel" htmlFor="interception-catch">
              Gefangen an (0–25)
            </label>
            <input
              autoComplete="off"
              className="sheetinput sheetinput-num"
              disabled={posting}
              id="interception-catch"
              inputMode="decimal"
              onChange={(event) => setCatchYards(event.target.value)}
              pattern="[0-9.,]*"
              type="text"
              value={catchYards}
            />
          </div>
          {catchInvalid ? (
            <p className="sheetwarn" role="alert">
              Die Feldposition liegt zwischen 0 und 25.
            </p>
          ) : null}
          <div className="sheetfield">
            <label className="sheetlabel" htmlFor="interception-return">
              Return-Yards (optional)
            </label>
            <input
              autoComplete="off"
              className="sheetinput sheetinput-num"
              disabled={posting}
              id="interception-return"
              inputMode="numeric"
              onChange={(event) => {
                setReturnYards(event.target.value);
                // Return yards and a pick six describe the same run: typing a
                // number means the defender was tackled, not in the endzone.
                if (event.target.value.trim() !== "") {
                  setPickSix(false);
                }
              }}
              onFocus={(event) => event.target.select()}
              pattern="[0-9]*"
              type="text"
              value={returnYards}
            />
          </div>
          <h3 className="sheetsection">
            Ball tot bei (optional, Sicht {teamName})
          </h3>
          <div aria-label="Feldhälfte" className="seg" role="group">
            <button
              aria-label="Ball tot: A eigene Hälfte"
              aria-pressed={deadBallSide === "A"}
              className={deadBallSide === "A" ? "sel" : undefined}
              disabled={posting || pickSix}
              onClick={() => setDeadBallSide("A")}
              type="button"
            >
              A · eigene
            </button>
            <button
              aria-label="Ball tot: B gegnerische Hälfte"
              aria-pressed={deadBallSide === "B"}
              className={deadBallSide === "B" ? "sel" : undefined}
              disabled={posting || pickSix}
              onClick={() => setDeadBallSide("B")}
              type="button"
            >
              B · gegnerische
            </button>
          </div>
          <div className="sheetfield">
            <label className="sheetlabel" htmlFor="interception-deadball">
              Ball tot bei (0–25)
            </label>
            <input
              autoComplete="off"
              className="sheetinput sheetinput-num"
              disabled={posting || pickSix}
              id="interception-deadball"
              inputMode="decimal"
              onChange={(event) => setDeadBallYards(event.target.value)}
              onFocus={(event) => event.target.select()}
              pattern="[0-9.,]*"
              type="text"
              value={deadBallYards}
            />
          </div>
          {pickSix ? (
            <p className="sheetnote">
              Pick six: Der Ball ist in der Endzone tot, der nächste Angriff
              startet an der eigenen 5 (Touchback).
            </p>
          ) : deadBallInvalid ? (
            <p className="sheetwarn" role="alert">
              Die Feldposition liegt zwischen 0 und 25.
            </p>
          ) : (
            <p className="sheetnote">
              {deadBall === null
                ? "Ohne Angabe: Touchback, der neue Angriff startet an der eigenen 5."
                : `Nächster Ballbesitz: ${opponentName} ab ${spotText(deadBall, geometry)}.`}
            </p>
          )}
          <div aria-label="Pick six" className="seg" role="group">
            <button
              aria-pressed={pickSix}
              className={pickSix ? "sel" : undefined}
              disabled={posting}
              onClick={() => {
                const next = !pickSix;
                setPickSix(next);
                // A touchdown has no return yardage to record.
                if (next) {
                  setReturnYards("");
                }
              }}
              type="button"
            >
              Pick six (Touchdown)
            </button>
          </div>
          <p className="sheetnote">
            Interception durch {opponentName}. Der Ballbesitz wechselt im
            Spielverlauf zu {opponentName}.
          </p>
        </>
      ) : null}
    </Sheet>
  );
}
