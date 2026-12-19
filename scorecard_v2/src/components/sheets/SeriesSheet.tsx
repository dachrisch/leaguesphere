import { useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { LABEL, WIRE } from "../../app/vocabulary";
import { t as translate } from "../../i18n/translate";

import type { GameLogEventInput, RosterPlayer } from "../../api/types";
import {
  FIELD_LENGTH,
  MIDFIELD,
  interceptionReturnSpot,
  mirror,
  spotText,
} from "../../app/drive";
import { spotValue } from "./FieldPositionSheet";
import JerseyPicker, { jerseyAllowed, jerseyOptions } from "../JerseyPicker";
import { errorMessage } from "./errors";
import Sheet from "./Sheet";
import { yardsText, yardsValue } from "./yards";

/** Which series/time entry the sheet is showing. */
export type SeriesMode =
  | "first"
  | "turnover"
  | "interception"
  | "time"
  | "timeout";

interface ModeInfo {
  title: string;
  /** Wire event name the server expects. */
  event: string;
  /** First Down and Interception may name a player, Turnover never does. */
  jersey: boolean;
}

const MODES: Record<SeriesMode, ModeInfo> = {
  first: { title: LABEL.first_down, event: WIRE.first_down, jersey: true },
  turnover: { title: LABEL.turnover, event: WIRE.turnover, jersey: false },
  interception: {
    title: LABEL.interception,
    event: WIRE.interception,
    jersey: true,
  },
  time: { title: LABEL.clock, event: WIRE.clock, jersey: false },
  timeout: { title: LABEL.timeout, event: WIRE.timeout, jersey: false },
};

export function isTimeMode(mode: SeriesMode): boolean {
  return mode === "time" || mode === "timeout";
}

/** Largest minutes value the input allows; both clocks are mm:ss. */
export function maxMinutes(): number {
  return 59;
}

/** Digits only, at most two of them. */
export function clockDigits(value: string): string {
  return value.replace(/\D/g, "").slice(0, 2);
}

/**
 * Validation for the two time fields, in the sheet's language.
 *
 * An empty field is a zero: an official who enters only minutes means
 * "mm:00", and one who enters only seconds means "00:ss" (the operator's call
 * on game 9316). Only both fields empty is an unfinished entry — the server
 * would otherwise store an empty text as the row's input.
 */
export function timeError(
  mode: SeriesMode,
  minutes: string,
  seconds: string,
): string | null {
  if (minutes === "" && seconds === "") {
    return translate("ui:series.timeError.missing");
  }
  if (Number(minutes) > maxMinutes()) {
    return mode === "time"
      ? translate("ui:series.timeError.clock")
      : translate("ui:series.timeError.timeout");
  }
  if (Number(seconds) > 59) {
    return translate("ui:series.timeError.seconds");
  }
  return null;
}

/**
 * The `input` text of a time row: the remaining game time as `mm:ss`.
 *
 * Both Spielzeit and Auszeit store *when* in the game they happened, so the
 * log, the timeout history and the old app's rows all read the same way. A
 * duration would answer "how long", not "when" — the question the officials
 * have to settle with the teams.
 */
export function clockInput(minutes: string, seconds: string): string {
  return `${(minutes === "" ? "0" : minutes).padStart(2, "0")}:${(
    seconds === "" ? "0" : seconds
  ).padStart(2, "0")}`;
}

/**
 * Payload of a non-time series entry; `Turnover` never names a player.
 *
 * A first down may carry the yards that moved the chains — the detail the
 * ticker and a later statistics pass read. `payload.yards` is the record,
 * `input` the text the log shows.
 */
export function seriesEvent(
  mode: SeriesMode,
  jersey: number | null,
  yards: number | null = null,
): GameLogEventInput {
  const { event, jersey: allowsJersey } = MODES[mode];
  const payload: GameLogEventInput =
    allowsJersey && jersey !== null
      ? { name: event, player: jersey }
      : { name: event };
  if (mode === "first" && yards !== null) {
    payload.payload = { yards };
    payload.input = yardsText(yards);
  }
  return payload;
}

/**
 * One interception, with where the return ended.
 *
 * R 5-1-1 puts the new series at the dead-ball spot, so the entry has to carry
 * it: without it the engine falls back to the own 5 (a touchback - correct for
 * a catch in the end zone, wrong for a 30-yard return). `deadBall` is already
 * the *new* offence's own-goal-based spot: the sheet takes the catch and the
 * return in the throwing offence's orientation and mirrors them
 * (`interceptionReturnSpot`), because the field only turns with the new
 * series. An optional end spot is entered in the same orientation and mirrored
 * on save; it wins over the catch and the return. The spot is optional because
 * a lower-league operator may only know "we have the ball"; the return yards
 * are stored for the statistics.
 */
export function interceptionEvent(
  jersey: number | null,
  deadBall: number | null,
  returnYards: number | null,
): GameLogEventInput {
  const event: GameLogEventInput = { name: WIRE.interception };
  if (jersey !== null) {
    event.player = jersey;
  }
  const payload: Record<string, unknown> = {};
  if (deadBall !== null) {
    payload.deadBall = deadBall;
  }
  if (returnYards !== null) {
    payload.returnYards = returnYards;
  }
  if (Object.keys(payload).length > 0) {
    event.payload = payload;
  }
  const detail: string[] = [];
  if (deadBall !== null) {
    // `deadBall` is set here, so the spot always has a label.
    detail.push(
      translate("ui:series.deadBallAt", { spot: spotText(deadBall)! }),
    );
  }
  if (returnYards !== null) {
    detail.push(translate("ui:series.returnYards", { yards: returnYards }));
  }
  if (detail.length > 0) {
    event.input = detail.join(" · ");
  }
  return event;
}

/** Payload of a Spielzeit/Auszeit entry. */
export function timeEvent(
  mode: SeriesMode,
  minutes: string,
  seconds: string,
): GameLogEventInput {
  return { name: MODES[mode].event, input: clockInput(minutes, seconds) };
}

interface SeriesSheetProps {
  mode: SeriesMode;
  /** Possession team — the side the entry is recorded for. */
  teamName: string;
  /** The other team; the defender of an interception. */
  opponentName: string;
  /** Side of the possession team. */
  side: RosterPlayer["side"];
  /**
   * Both sides as loaded from `GET /api/game/<id>/roster`, `null` while the
   * request is still running.
   */
  roster: RosterPlayer[] | null;
  /** The game's passcheck is confirmed: the entered jersey must be on it. */
  strict?: boolean;
  /**
   * Writes the events and resolves once the server answered with the new log.
   * Rejects on failure — the sheet then stays open and shows the message.
   */
  onSubmit: (events: GameLogEventInput[]) => Promise<void>;
  onClose: () => void;
  /** Back to the popup this one was opened from. */
  onBack?: () => void;
  /** Timeouts already recorded, for the history under the Auszeit fields. */
  timeouts?: TimeoutRecord[];
  /** The definition's timeouts per half (`timeouts.per_half`). */
  perHalf?: number;
  /** The half the entry belongs to. */
  half?: number;
}

/** One recorded Auszeit as the history lists it. */
export interface TimeoutRecord {
  team: string;
  half: number;
  /** The remaining game time the entry stored (`mm:ss`). */
  time: string;
}

/**
 * One sheet for the five series and time entries.
 *
 * An interception is credited to the **defender** — the team that did not have
 * the ball — because the defense statistics read the row's team as the team
 * that made the play. The jersey list therefore comes from the opponent's
 * roster and the write payload names the opponent, not the passer.
 */
export default function SeriesSheet({
  mode,
  teamName,
  opponentName,
  side,
  roster,
  strict = false,
  onSubmit,
  onClose,
  onBack,
  timeouts = [],
  perHalf = 2,
  half = 1,
}: SeriesSheetProps) {
  const { t } = useTranslation();
  const info = MODES[mode];
  const time = isTimeMode(mode);
  const minutesId = useId();
  const secondsId = useId();
  const yardsId = useId();
  const catchId = useId();
  const deadBallId = useId();
  const returnId = useId();

  const [jersey, setJersey] = useState<number | null>(null);
  const [yards, setYards] = useState("");
  /**
   * Where the interception was caught and how far it was returned, both in
   * the throwing offence's orientation: A its own half, B the half it
   * attacked.
   */
  const [catchSide, setCatchSide] = useState<"A" | "B">("A");
  const [catchYards, setCatchYards] = useState("");
  const [deadBallSide, setDeadBallSide] = useState<"A" | "B">("A");
  const [deadBallYards, setDeadBallYards] = useState("");
  const [returnYards, setReturnYards] = useState("");
  const [minutes, setMinutes] = useState("");
  const [seconds, setSeconds] = useState("");
  const [touched, setTouched] = useState(false);
  const [posting, setPosting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // See TouchdownSheet: two synchronous taps must not both reach onSubmit.
  const saving = useRef(false);
  const minutesRef = useRef<HTMLInputElement>(null);
  const secondsRef = useRef<HTMLInputElement>(null);

  // The clock is the entry the official almost always opens this sheet for:
  // start in the minutes field, with its (usually empty) value selected, and
  // never let that focus scroll the board away behind the sheet.
  useEffect(() => {
    if (!time) {
      return;
    }
    minutesRef.current?.focus({ preventScroll: true });
    minutesRef.current?.select();
  }, [time]);

  /** A tap on a clock field replaces its digits instead of inserting beside them. */
  const selectClock = (event: { currentTarget: HTMLInputElement }): void => {
    event.currentTarget.select();
  };

  const intercepts = mode === "interception";
  const jerseySide: RosterPlayer["side"] = intercepts
    ? side === "home"
      ? "away"
      : "home"
    : side;
  const displayTeam = intercepts ? opponentName : teamName;

  const players =
    roster === null
      ? []
      : roster.filter((player) => player.side === jerseySide);
  const options = jerseyOptions(players);
  const loading = roster === null;
  const validation = time ? timeError(mode, minutes, seconds) : null;
  const catchLine = spotValue(catchYards);
  const catchInvalid =
    intercepts &&
    catchLine !== null &&
    (catchLine < 0 || catchLine > MIDFIELD);
  const catchSpot =
    catchLine === null
      ? null
      : Math.round(
          (catchSide === "A" ? catchLine : FIELD_LENGTH - catchLine) * 10,
        ) / 10;
  // The optional end spot is entered in the throwing offence's orientation,
  // like the catch and the return; it wins over them and is mirrored on save.
  const deadBallLine = spotValue(deadBallYards);
  const deadBallInvalid =
    intercepts &&
    deadBallLine !== null &&
    (deadBallLine < 0 || deadBallLine > MIDFIELD);
  const deadBallSpot =
    deadBallLine === null
      ? null
      : Math.round(
          (deadBallSide === "A" ? deadBallLine : FIELD_LENGTH - deadBallLine) *
            10,
        ) / 10;
  // The catch and the return are entered before the field turns; the row keeps
  // the dead ball the way the new offence reads it (`interceptionReturnSpot`).
  const derivedDeadBall = interceptionReturnSpot(
    catchSpot,
    yardsValue(returnYards),
  );
  const deadBall = intercepts
    ? deadBallSpot === null
      ? derivedDeadBall
      : mirror(deadBallSpot)
    : null;
  const ready =
    !posting &&
    validation === null &&
    !catchInvalid &&
    !deadBallInvalid &&
    (jersey === null || jerseyAllowed(players, jersey, strict));

  const save = async (): Promise<void> => {
    if (saving.current || !ready) { // pragma: no branch -- the save button is disabled while a write is in flight
      return;
    }
    saving.current = true;
    setPosting(true);
    setError(null);
    try {
      await onSubmit(
        time
          ? [timeEvent(mode, minutes, seconds)]
          : intercepts
            ? [
                interceptionEvent(
                  jersey,
                  deadBall,
                  yardsValue(returnYards),
                ),
              ]
            : [seriesEvent(mode, jersey, yardsValue(yards))],
      );
      onClose();
    } catch (failure) {
      saving.current = false;
      setPosting(false);
      setError(errorMessage(failure, t("ui:series.saveError")));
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
          {posting ? t("ui:series.saving") : t("ui:series.save")}
        </button>
      }
      onBack={onBack}
      onClose={onClose}
      title={info.title}
    >
      <p className="sheetnote">{displayTeam}</p>

      {time ? (
        <div className="timefields">
          <div className="sheetfield">
            <label className="sheetlabel" htmlFor={minutesId}>
              {t("ui:series.minutes")}
            </label>
            <input
              autoComplete="off"
              className="sheetinput sheetinput-clock"
              disabled={posting}
              id={minutesId}
              inputMode="numeric"
              maxLength={2}
              onChange={(event) => {
                const digits = clockDigits(event.target.value);
                setMinutes(digits);
                setTouched(true);
                // Two digits are the whole minutes field: hand over to seconds
                // so the official never has to reach for the second box.
                if (digits.length === 2) {
                  secondsRef.current?.focus({ preventScroll: true });
                }
              }}
              onClick={selectClock}
              onFocus={selectClock}
              pattern="[0-9]*"
              placeholder={mode === "time" ? "00" : "0"}
              ref={minutesRef}
              type="text"
              value={minutes}
            />
          </div>
          <span aria-hidden="true" className="timesep">
            :
          </span>
          <div className="sheetfield">
            <label className="sheetlabel" htmlFor={secondsId}>
              {t("ui:series.seconds")}
            </label>
            <input
              autoComplete="off"
              className="sheetinput sheetinput-clock"
              disabled={posting}
              id={secondsId}
              inputMode="numeric"
              maxLength={2}
              onChange={(event) => {
                setSeconds(clockDigits(event.target.value));
                setTouched(true);
              }}
              onClick={selectClock}
              onFocus={selectClock}
              pattern="[0-9]*"
              placeholder="00"
              ref={secondsRef}
              type="text"
              value={seconds}
            />
          </div>
        </div>
      ) : null}

      {time ? (
        <p className="sheetnote">
          {mode === "time"
            ? t("ui:series.clockNote")
            : t("ui:series.timeoutNote")}
        </p>
      ) : null}

      {touched && validation !== null ? (
        <p className="sheetwarn" role="alert">
          {validation}
        </p>
      ) : null}

      {!time && mode === "first" ? (
        <div className="sheetfield">
          <label className="sheetlabel" htmlFor={yardsId}>
            {t("ui:series.yardsLabel")}
          </label>
          <input
            autoComplete="off"
            className="sheetinput sheetinput-num"
            disabled={posting}
            id={yardsId}
            inputMode="decimal"
            onChange={(changeEvent) => setYards(changeEvent.target.value)}
            pattern="[0-9.,]*"
            type="text"
            value={yards}
          />
        </div>
      ) : null}

      {!time && info.jersey ? (
        <>
          <h3 className="sheetsection">
            {intercepts
              ? t("ui:series.jerseyTitleDefender")
              : t("ui:series.jerseyTitle")}
          </h3>
          {loading ? (
            <p className="sheetnote" role="status">
              {t("ui:series.rosterLoading")}
            </p>
          ) : options.length === 0 ? (
            <p className="sheetnote">
              {t("ui:series.noRoster")}
            </p>
          ) : (
            <JerseyPicker
              disabled={posting}
              groupLabel={
                intercepts
                  ? t("ui:series.jerseyTitleDefender")
                  : t("ui:series.jerseyTitle")
              }
              label={t("ui:series.jerseyLabel")}
              onChange={setJersey}
              optionalLabel={t("ui:jersey.withoutNumber")}
              players={players}
              strict={strict}
              value={jersey}
            />
          )}
        </>
      ) : null}

      {mode === "turnover" ? (
        <p className="sheetnote">
          {t("ui:series.turnoverNote", { team: teamName })}
        </p>
      ) : null}

      {intercepts ? (
        // The interception block is the play sheet's: it reuses those keys.
        <>
          <h3 className="sheetsection">
            {t("ui:play.interception.catchTitle", { team: teamName })}
          </h3>
          <p className="sheetnote">
            {t("ui:play.interception.catchNote")}
          </p>
          <div aria-label={t("ui:field.half")} className="seg" role="group">
            <button
              aria-pressed={catchSide === "A"}
              className={catchSide === "A" ? "sel" : undefined}
              disabled={posting}
              onClick={() => setCatchSide("A")}
              type="button"
            >
              {t("ui:field.own")}
            </button>
            <button
              aria-pressed={catchSide === "B"}
              className={catchSide === "B" ? "sel" : undefined}
              disabled={posting}
              onClick={() => setCatchSide("B")}
              type="button"
            >
              {t("ui:field.opponent")}
            </button>
          </div>
          <div className="sheetfield">
            <label className="sheetlabel" htmlFor={catchId}>
              {t("ui:play.interception.catchLabel")}
            </label>
            <input
              autoComplete="off"
              className="sheetinput sheetinput-num"
              disabled={posting}
              id={catchId}
              inputMode="decimal"
              onChange={(changeEvent) => setCatchYards(changeEvent.target.value)}
              pattern="[0-9.,]*"
              type="text"
              value={catchYards}
            />
          </div>
          {catchInvalid ? (
            <p className="sheetwarn" role="alert">
              {t("ui:play.interception.spotInvalid")}
            </p>
          ) : null}
          <div className="sheetfield">
            <label className="sheetlabel" htmlFor={returnId}>
              {t("ui:play.interception.returnLabel")}
            </label>
            <input
              autoComplete="off"
              className="sheetinput sheetinput-num"
              disabled={posting}
              id={returnId}
              inputMode="numeric"
              onChange={(changeEvent) => setReturnYards(changeEvent.target.value)}
              pattern="[0-9]*"
              type="text"
              value={returnYards}
            />
          </div>
          <h3 className="sheetsection">
            {t("ui:play.interception.deadBallTitle", { team: teamName })}
          </h3>
          <div aria-label={t("ui:field.half")} className="seg" role="group">
            <button
              aria-label={t("ui:play.interception.deadBallOwn")}
              aria-pressed={deadBallSide === "A"}
              className={deadBallSide === "A" ? "sel" : undefined}
              disabled={posting}
              onClick={() => setDeadBallSide("A")}
              type="button"
            >
              {t("ui:field.own")}
            </button>
            <button
              aria-label={t("ui:play.interception.deadBallOpponent")}
              aria-pressed={deadBallSide === "B"}
              className={deadBallSide === "B" ? "sel" : undefined}
              disabled={posting}
              onClick={() => setDeadBallSide("B")}
              type="button"
            >
              {t("ui:field.opponent")}
            </button>
          </div>
          <div className="sheetfield">
            <label className="sheetlabel" htmlFor={deadBallId}>
              {t("ui:play.interception.deadBallLabel")}
            </label>
            <input
              autoComplete="off"
              className="sheetinput sheetinput-num"
              disabled={posting}
              id={deadBallId}
              inputMode="decimal"
              onChange={(changeEvent) => setDeadBallYards(changeEvent.target.value)}
              pattern="[0-9.,]*"
              type="text"
              value={deadBallYards}
            />
          </div>
          {deadBallInvalid ? (
            <p className="sheetwarn" role="alert">
              {t("ui:play.interception.spotInvalid")}
            </p>
          ) : (
            <p className="sheetnote">
              {deadBall === null
                ? t("ui:play.interception.touchback")
                : t("ui:play.interception.nextPossession", {
                    team: opponentName,
                    // `deadBall` is set here, so the spot always has a label.
                    spot: spotText(deadBall)!,
                  })}
            </p>
          )}
          <p className="sheetnote">
            {t("ui:play.interception.resultNote", { team: opponentName })}
          </p>
        </>
      ) : null}

      {mode === "timeout" ? (
        <TimeoutHistory
          half={half}
          perHalf={perHalf}
          teams={[teamName, opponentName]}
          timeouts={timeouts}
        />
      ) : null}
    </Sheet>
  );
}

/**
 * How many timeouts each side has taken, and when — the facts the officials
 * have to settle with the teams ("you already took one in the first half").
 *
 * Read from the log rows, never counted server-side: a deleted row disappears
 * from the history the moment it is undone.
 */
export function TimeoutHistory({
  teams,
  timeouts,
  half = 1,
  perHalf = 2,
}: {
  teams: string[];
  timeouts: TimeoutRecord[];
  half?: number;
  perHalf?: number;
}) {
  const { t } = useTranslation();
  return (
    <section
      aria-label={t("ui:series.historySection")}
      className="timeouthistory"
    >
      <h3 className="sheetsection">{t("ui:series.historySection")}</h3>
      {teams.map((team) => {
        const taken = timeouts.filter((entry) => entry.team === team);
        const thisHalf = taken.filter((entry) => entry.half === half).length;
        const exhausted = thisHalf >= perHalf;
        return (
          <div key={team}>
            <p className="timeoutteam">
              <span className="timeoutname">{team}</span>{" "}
              {taken.length === 0
                ? t("ui:series.historyNone")
                : taken
                    .map((entry) =>
                      t("ui:series.historyEntry", {
                        half: entry.half,
                        time: entry.time,
                      }),
                    )
                    .join(" · ") +
                  " " +
                  t("ui:series.historyCount", { count: taken.length })}
            </p>
            <p className={exhausted ? "sheetwarn" : "sheetnote"} role="status">
              {exhausted
                ? t("ui:series.historyExhausted", {
                    count: thisHalf,
                    perHalf,
                  })
                : t("ui:series.historyPerHalf", {
                    count: thisHalf,
                    perHalf,
                  })}
            </p>
          </div>
        );
      })}
    </section>
  );
}
