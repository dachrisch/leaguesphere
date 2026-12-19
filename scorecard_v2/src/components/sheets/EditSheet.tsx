import { useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { WIRE, wiresOf } from "../../app/vocabulary";

import type { GameLogEventInput, RosterPlayer } from "../../api/types";
import { FIELD_LENGTH, MIDFIELD, SERIES_START, formatYards } from "../../app/drive";
import JerseyPicker, { jerseyAllowed, jerseyOptions } from "../JerseyPicker";
import QuarterbackPick from "../QuarterbackPick";
import { MAX_CHALLENGE_TEXT } from "../../app/limits";
import { errorMessage } from "./errors";
import { fieldPositionEvent, spotValue, type FieldSide } from "./FieldPositionSheet";
import { playInput, type PlayType } from "./PlaySheet";
import Sheet from "./Sheet";
import { yardsValue } from "./yards";

/**
 * Which detail of one log row the sheet corrects.
 *
 * Every row the app wrote can be corrected - the meeting of 2026-11-05
 * (24:50-25:46) found rows an operator could only reset - so the field
 * follows what the row actually carries: a number, a clock, a free text, a
 * play's yards or the spot.
 */
export type EditField = "jersey" | "clock" | "text" | "play" | "fieldpos";

/** Rows whose detail is the game time of the entry. */
const CLOCK_EVENTS = wiresOf("clock", "timeout");

/** Rows whose detail is free text. */
const TEXT_EVENTS = wiresOf("challenge", "turnover");

/** Rows that carry a scrimmage play. */
const PLAY_EVENTS = wiresOf("pass", "pass_incomplete", "run", "sack");

const FIELD_EVENT = WIRE.field_position;

export function editField(event: string): EditField {
  if (CLOCK_EVENTS.has(event)) {
    return "clock";
  }
  if (PLAY_EVENTS.has(event)) {
    return "play";
  }
  if (TEXT_EVENTS.has(event)) {
    return "text";
  }
  if (event === FIELD_EVENT) {
    return "fieldpos";
  }
  return "jersey";
}

/**
 * Whether a scoring row needs a number.
 *
 * Not any more: since the score belongs to the team (IFAF R 8-1-1), a jersey
 * is optional detail even on a touchdown. Kept as a function because the
 * sheet and its callers ask the question by name.
 */
export function jerseyRequired(): boolean {
  // Since the score belongs to the team (IFAF R 8-1-1) no row needs a number.
  return false;
}

/** The play type a row's event name stands for. */
export function playTypeOf(event: string): PlayType {
  if (event === WIRE.run) {
    return "run";
  }
  if (event === WIRE.sack) {
    return "sack";
  }
  return "pass";
}

/** `mm:ss` / `m:ss` → `[minutes, seconds]`; empty parts for anything else. */
export function parseClock(input: string | null): [string, string] {
  const [minutes = "", seconds = ""] = (input ?? "").split(":");
  return [
    /^\d{1,2}$/.test(minutes.trim()) ? minutes.trim() : "",
    /^\d{1,2}$/.test(seconds.trim()) ? seconds.trim() : "",
  ];
}

/** The payload keys a play carries, for rebuilding its text. */
function playPayload(payload: Record<string, unknown> | null | undefined): {
  qb: number | null;
  complete: boolean;
  defender: number | null;
  deflection: boolean;
} {
  const qb = typeof payload?.qb === "number" ? payload.qb : null;
  const complete = payload?.complete !== false;
  const defense = payload?.defense;
  const defender =
    typeof defense === "object" && defense !== null && "player" in defense
      ? Number((defense as { player?: unknown }).player) || null
      : null;
  const deflection =
    typeof defense === "object" &&
    defense !== null &&
    (defense as { deflection?: unknown }).deflection === true;
  return { qb, complete, defender, deflection };
}

/** The spot inside a **Feldposition** row (`ballOn`, own-goal-based). */
function spotOfPayload(payload: Record<string, unknown> | null | undefined): number {
  const ballOn = payload?.ballOn;
  return typeof ballOn === "number" && Number.isFinite(ballOn)
    ? ballOn
    : SERIES_START;
}

/**
 * The corrected event, ready to be written.
 *
 * The name stays the row's own event name, so a corrected touchdown is still a
 * touchdown; only the detail the officials mistyped changes. Free text the
 * event carries (a penalty's name) is kept.
 */
export function editEvent(
  event: string,
  {
    jersey = null,
    minutes = "",
    seconds = "",
    input = null,
    payload = null,
    yards = null,
    spot = null,
    text = null,
    qb = undefined,
    defender = undefined,
  }: {
    jersey?: number | null;
    minutes?: string;
    seconds?: string;
    input?: string | null;
    payload?: Record<string, unknown> | null;
    yards?: number | null;
    side?: FieldSide;
    spot?: number | null;
    text?: string | null;
    /** The corrected thrower; `undefined` keeps the stored one. */
    qb?: number | null;
    /** The corrected defender; `undefined` keeps the stored one, `null` clears. */
    defender?: number | null;
  } = {},
): GameLogEventInput {
  switch (editField(event)) {
    case "clock":
      return {
        name: event,
        input: `${(minutes === "" ? "0" : minutes).padStart(2, "0")}:${(
          seconds === ""
            ? "0"
            : seconds
        ).padStart(2, "0")}`,
      };
    case "text": {
      const note = (text ?? input ?? "").trim();
      return note === "" ? { name: event } : { name: event, input: note };
    }
    case "fieldpos": {
      // `spot` is the absolute spot the sheet built from side + yard line;
      // without one the stored payload decides.
      const ballOn = spot ?? spotOfPayload(payload);
      const ownSide: FieldSide = ballOn > MIDFIELD ? "B" : "A";
      const own = ballOn > MIDFIELD ? FIELD_LENGTH - ballOn : ballOn;
      return fieldPositionEvent(ownSide, own);
    }
    case "play": {
      const value = yards ?? 0;
      const signed = event === WIRE.sack ? -Math.abs(value) : value;
      const previous = playPayload(payload);
      const complete = previous.complete;
      // A per-play correction of the thrower: `undefined` means the sheet did
      // not touch it, `null` means the pass had nobody (a team entry).
      const thrower = qb === undefined ? previous.qb : qb;
      // `undefined` keeps the stored defender, `null` removes him.
      const nextDefender =
        defender === undefined ? previous.defender : defender;
      // An incomplete pass with a defender is a deflection, a complete one a
      // tackle — the same rule the play sheet writes.
      const deflection =
        nextDefender !== null && event === WIRE.pass_incomplete;
      const text = playInput({
        type: playTypeOf(event),
        complete,
        yards: signed,
        qb: thrower,
        defender: nextDefender,
        deflection,
      });
      // The envelope builder folds `input` *into* the payload, and the
      // projector prefers `payload.input`; a corrected play must therefore
      // carry the new text there too, or the old "0 Yards" survives the edit.
      const nextPayload: Record<string, unknown> = {
        ...(payload ?? {}),
        yards: signed,
        input: text,
      };
      if (nextDefender === null) {
        delete nextPayload.defense;
      } else {
        nextPayload.defense = deflection
          ? { player: nextDefender, deflection: true }
          : { player: nextDefender };
      }
      if (playTypeOf(event) === "pass") {
        // The projectors read `payload.qb`; a cleared thrower has to go.
        if (thrower === null) {
          delete nextPayload.qb;
        } else {
          nextPayload.qb = thrower;
        }
      }
      return {
        name: event,
        player: jersey ?? undefined,
        input: text,
        payload: nextPayload,
      };
    }
    default: {
      const next: GameLogEventInput = { name: event };
      if (jersey !== null) {
        next.player = jersey;
      }
      if (input !== null && input !== "") {
        next.input = input;
      }
      return next;
    }
  }
}

interface EditSheetProps {
  /** The log row's event name (`Touchdown`, `Pass`, …). */
  event: string;
  /** The row's team, printed so the correction cannot hit the wrong side. */
  teamName: string;
  /** The row's half. */
  half: number;
  /** Side of the row's team, for the jersey list. */
  side: RosterPlayer["side"];
  /** Both sides as loaded from the API, `null` while the request runs. */
  roster: RosterPlayer[] | null;
  /** The game's passcheck is confirmed: every entered jersey must be on it. */
  strict?: boolean;
  /** The other team, so the defense picker names it. */
  opponentName?: string;
  /** The stored jersey of the row. */
  jersey: number | null;
  /** The stored `input` of the row (clock text, penalty name). */
  input: string | null;
  /** The structured detail of the row (yards, quarterback, spot). */
  payload?: Record<string, unknown> | null;
  onSubmit: (event: GameLogEventInput) => Promise<void>;
  onClose: () => void;
}

/**
 * Correct one log row.
 *
 * The sheet writes a **new** event and the screen then undoes the old one, the
 * same correction path the log already uses. A row that the old app wrote (no
 * event `seq`) is not offered at all - there is nothing to correct.
 */
export default function EditSheet({
  event,
  teamName,
  half,
  side,
  roster,
  strict = false,
  opponentName,
  jersey,
  input,
  payload = null,
  onSubmit,
  onClose,
}: EditSheetProps) {
  const { t } = useTranslation();
  const opponent = opponentName ?? t("ui:edit.opponentFallback");
  const field = editField(event);
  const [storedMinutes, storedSeconds] = parseClock(input);
  const [value, setValue] = useState<number | null>(jersey);
  const [minutes, setMinutes] = useState(storedMinutes);
  const [seconds, setSeconds] = useState(storedSeconds);
  const [text, setText] = useState(input ?? "");
  const storedSpot = spotOfPayload(payload);
  const storedOwn = storedSpot > MIDFIELD ? FIELD_LENGTH - storedSpot : storedSpot;
  const [spotSide, setSpotSide] = useState<FieldSide>(
    storedSpot > MIDFIELD ? "B" : "A",
  );
  const [spotText, setSpotText] = useState(formatYards(storedOwn));
  const [playYards, setPlayYards] = useState(
    String(Math.abs(Number(payload?.yards ?? 0)) || 0),
  );
  const [playLoss, setPlayLoss] = useState(Number(payload?.yards ?? 0) < 0);
  const storedDefense = playPayload(payload);
  const [qb, setQb] = useState<number | null>(storedDefense.qb);
  const [defender, setDefender] = useState<number | null>(
    storedDefense.defender,
  );
  const [posting, setPosting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Two synchronous taps must not both write a correction.
  const saving = useRef(false);
  const minutesId = useId();
  const secondsId = useId();
  const textId = useId();
  const yardsId = useId();
  const spotId = useId();

  const players =
    roster === null ? [] : roster.filter((player) => player.side === side);
  const defenders =
    roster === null ? [] : roster.filter((player) => player.side !== side);
  const options = jerseyOptions(players);
  const required = field === "jersey" && jerseyRequired();
  const clockMissing = field === "clock" && minutes === "" && seconds === "";
  const spotValueNumber = spotValue(spotText);
  const spotMissing = field === "fieldpos" && spotValueNumber === null;
  const spotOutOfRange =
    field === "fieldpos" &&
    spotValueNumber !== null &&
    (spotValueNumber < 0 || spotValueNumber > MIDFIELD);
  // An empty or unreadable distance must not become a 0-yard row: the sheet
  // would silently "correct" the play to something else.
  const playYardsInvalid = field === "play" && yardsValue(playYards) === null;
  const jerseyInvalid =
    (value !== null && !jerseyAllowed(players, value, strict)) ||
    (qb !== null && !jerseyAllowed(players, qb, strict)) ||
    (defender !== null && !jerseyAllowed(defenders, defender, strict));
  const ready =
    !posting && // pragma: no branch -- no editable row requires a jersey, so the last term never evaluates
    !clockMissing &&
    !spotMissing &&
    !spotOutOfRange &&
    !playYardsInvalid &&
    !jerseyInvalid &&
    (!required || value !== null);

  const save = async (): Promise<void> => {
    if (saving.current || !ready) { // pragma: no branch -- a second synchronous call is stopped here; the button is disabled after the first tap
      return;
    }
    saving.current = true;
    setPosting(true);
    setError(null);
    try {
      await onSubmit(
        editEvent(event, {
          jersey: value,
          minutes,
          seconds,
          input,
          payload,
          // the sheet's loss switch is the sign the play sheet writes too
          yards: playLoss
            ? -(yardsValue(playYards) ?? 0) // pragma: no branch -- `ready` rejects an unreadable distance
            : (yardsValue(playYards) ?? 0), // pragma: no branch -- `ready` rejects an unreadable distance
          side: spotSide,
          spot:
            spotValueNumber === null // pragma: no branch -- a fieldpos row cannot save without a spot
              ? null
              : Math.round(
                  (spotSide === "A"
                    ? spotValueNumber
                    : FIELD_LENGTH - spotValueNumber) * 10,
                ) / 10,
          text,
          qb,
          defender,
        }),
      );
      onClose();
    } catch (failure) {
      saving.current = false;
      setPosting(false);
      setError(errorMessage(failure, t("ui:edit.saveError")));
    }
  };

  return (
    <Sheet
      busy={posting}
      error={error}
      footer={
        <button
          className="startbtn"
          disabled={!ready}
          onClick={() => void save()}
          type="button"
        >
          {posting ? t("ui:edit.saving") : t("ui:edit.save")}
        </button>
      }
      onClose={onClose}
      title={t("ui:edit.title", { event })}
    >
      <p className="sheetnote">
        {t("ui:edit.half", { team: teamName, half })}
      </p>

      {field === "clock" ? (
        <>
          <div className="timefields">
            <div className="sheetfield">
              <label className="sheetlabel" htmlFor={minutesId}>
                {t("ui:edit.clock.minutes")}
              </label>
              <input
                autoComplete="off"
                className="sheetinput sheetinput-clock"
                disabled={posting}
                id={minutesId}
                inputMode="numeric"
                maxLength={2}
                onChange={(changeEvent) =>
                  setMinutes(changeEvent.target.value.replace(/\D/g, ""))
                }
                pattern="[0-9]*"
                type="text"
                value={minutes}
              />
            </div>
            <span aria-hidden="true" className="timesep">
              :
            </span>
            <div className="sheetfield">
              <label className="sheetlabel" htmlFor={secondsId}>
                {t("ui:edit.clock.seconds")}
              </label>
              <input
                autoComplete="off"
                className="sheetinput sheetinput-clock"
                disabled={posting}
                id={secondsId}
                inputMode="numeric"
                maxLength={2}
                onChange={(changeEvent) =>
                  setSeconds(changeEvent.target.value.replace(/\D/g, ""))
                }
                pattern="[0-9]*"
                type="text"
                value={seconds}
              />
            </div>
          </div>
          <p className="sheetnote">
            {t("ui:edit.clock.note")}
          </p>
        </>
      ) : null}

      {field === "text" ? (
        <div className="sheetfield">
          <label className="sheetlabel" htmlFor={textId}>
            {t("ui:edit.textLabel")}
          </label>
          <input
            autoComplete="off"
            className="sheetinput"
            disabled={posting}
            id={textId}
            maxLength={
              event === WIRE.challenge ? MAX_CHALLENGE_TEXT : undefined
            }
            onChange={(changeEvent) => setText(changeEvent.target.value)}
            type="text"
            value={text}
          />
        </div>
      ) : null}

      {field === "play" ? (
        <>
          <h3 className="sheetsection">{t("ui:edit.play.section")}</h3>
          <div
            aria-label={t("ui:edit.play.direction")}
            className="seg"
            role="group"
          >
            <button
              aria-pressed={!playLoss}
              className={!playLoss ? "sel" : undefined}
              disabled={posting}
              onClick={() => setPlayLoss(false)}
              type="button"
            >
              {t("ui:edit.play.gain")}
            </button>
            <button
              aria-pressed={playLoss}
              className={playLoss ? "sel" : undefined}
              disabled={posting}
              onClick={() => setPlayLoss(true)}
              type="button"
            >
              {t("ui:edit.play.loss")}
            </button>
          </div>
          <div className="sheetfield">
            <label className="sheetlabel" htmlFor={yardsId}>
              {t("ui:edit.play.yards")}
            </label>
            <input
              autoComplete="off"
              className="sheetinput sheetinput-num"
              disabled={posting}
              id={yardsId}
              inputMode="decimal"
              onChange={(changeEvent) => {
                if (changeEvent.target.value.includes("-")) {
                  setPlayLoss(true);
                }
                // The comma is the half yard, not a character to filter away.
                setPlayYards(
                  changeEvent.target.value
                    .replace(/-/g, "")
                    .replace(/[^0-9.,]/g, "")
                    .slice(0, 4),
                );
              }}
              pattern="[0-9.,]*"
              type="text"
              value={playYards}
            />
          </div>
          {playYardsInvalid ? (
            <p className="sheetwarn" role="alert">
              {t("ui:edit.play.yardsInvalid")}
            </p>
          ) : null}
          {playTypeOf(event) === "pass" ? (
            <>
              <h3 className="sheetsection">{t("ui:edit.play.qbSection")}</h3>
              <QuarterbackPick
                disabled={posting}
                label={t("ui:edit.play.qbLabel")}
                onChange={setQb}
                roster={roster}
                side={side}
                strict={strict}
                value={qb}
              />
              <p className="sheetnote">
                {t("ui:edit.play.qbNote")}
              </p>
              <h3 className="sheetsection">
                {event === WIRE.pass_incomplete
                  ? t("ui:edit.play.deflection", { opponent })
                  : t("ui:edit.play.tackle", { opponent })}
              </h3>
              <JerseyPicker
                disabled={posting}
                groupLabel={t("ui:edit.play.defenseGroup")}
                label={t("ui:jersey.defense")}
                onChange={setDefender}
                optionalLabel={t("ui:jersey.withoutNumber")}
                players={defenders}
                strict={strict}
                value={defender}
              />
            </>
          ) : null}
        </>
      ) : null}

      {field === "fieldpos" ? (
        <>
          <div aria-label={t("ui:field.half")} className="seg" role="group">
            <button
              aria-pressed={spotSide === "A"}
              className={spotSide === "A" ? "sel" : undefined}
              disabled={posting}
              onClick={() => setSpotSide("A")}
              type="button"
            >
              {t("ui:field.own")}
            </button>
            <button
              aria-pressed={spotSide === "B"}
              className={spotSide === "B" ? "sel" : undefined}
              disabled={posting}
              onClick={() => setSpotSide("B")}
              type="button"
            >
              {t("ui:field.opponent")}
            </button>
          </div>
          <div className="sheetfield">
            <label className="sheetlabel" htmlFor={spotId}>
              {t("ui:edit.fieldpos.yardsLabel")}
            </label>
            <input
              autoComplete="off"
              className="sheetinput sheetinput-num"
              disabled={posting}
              id={spotId}
              inputMode="decimal"
              onChange={(changeEvent) => setSpotText(changeEvent.target.value)}
              pattern="[0-9.,]*"
              type="text"
              value={spotText}
            />
          </div>
          {spotMissing || spotOutOfRange ? (
            <p className="sheetwarn" role="alert">
              {t("ui:edit.fieldpos.yardsWarning")}
            </p>
          ) : null}
        </>
      ) : null}

      {field === "jersey" || field === "play" ? (
        roster === null || options.length === 0 ? (
          <p className="sheetnote">
            {t("ui:edit.jersey.noRoster")}
          </p>
        ) : (
          <>
            <h3 className="sheetsection">
              {required /* pragma: no branch -- no editable row requires a jersey today */ ? t("ui:edit.jersey.titleRequired") : t("ui:edit.jersey.titleOptional")}
            </h3>
            <JerseyPicker
              disabled={posting}
              groupLabel={t("ui:edit.jersey.group")}
              label={t("ui:edit.jersey.label")}
              onChange={setValue}
              optionalLabel={required ? undefined : t("ui:jersey.withoutNumber")} // pragma: no branch -- no editable row requires a jersey today
              players={players}
              strict={strict}
              value={value}
            />
          </>
        )
      ) : null}
    </Sheet>
  );
}
