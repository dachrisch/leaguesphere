import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { LABEL } from "../../app/vocabulary";

import BreakCountdown from "../BreakCountdown";
import {
  clockDigits,
  clockInput,
  maxMinutes,
  TimeoutHistory,
  type TimeoutRecord,
} from "./SeriesSheet";
import { errorMessage } from "./errors";
import Sheet from "./Sheet";

/** A timeout's default length from the definition (`timeouts.seconds`). */
export const TIMEOUT_SECONDS = 60;

interface TimeoutSheetProps {
  teamName: string;
  /** The other team, so the sheet can switch without closing it. */
  opponentName?: string | null;
  /** Switch the team whose timeout is entered. */
  onTeam?: (team: string) => void;
  /** Timeouts this team already took this half. */
  used: number;
  /** The definition's `timeouts.per_half`. */
  perHalf: number;
  /** The definition's `timeouts.seconds`. */
  seconds?: number;
  /** The half the entry belongs to, for the history. */
  half?: number;
  /** Every timeout still on the board, so the sheet can say when. */
  timeouts?: TimeoutRecord[];
  disabled?: boolean;
  /** Writes the **Auszeit** row; the optional game time travels as its input. */
  onSubmit: (gameTime: string | null) => Promise<void>;
  onClose: () => void;
}

/**
 * The **Auszeit** dialog: a short entry form and the 60-second countdown.
 *
 * The game time is optional (one empty field counts as zero, both empty means
 * "no time given"). A team that has used its allowance gets a warning and has
 * to tap again — *field calls win*, but the foul is never a silent single tap
 * (Q2, 2026-11-08). The countdown is device-local: the app runs no clock and
 * the timeout itself is the game event.
 */
export default function TimeoutSheet({
  teamName,
  opponentName = null,
  onTeam,
  used,
  perHalf,
  seconds = TIMEOUT_SECONDS,
  half = 1,
  timeouts = [],
  disabled = false,
  onSubmit,
  onClose,
}: TimeoutSheetProps) {
  const { t } = useTranslation();
  const [minutes, setMinutes] = useState("");
  const [secs, setSecs] = useState("");
  const [armed, setArmed] = useState(false);
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const [posting, setPosting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const saving = useRef(false);
  const minutesRef = useRef<HTMLInputElement>(null);
  const secondsRef = useRef<HTMLInputElement>(null);

  // The clock is what the dialog is opened for: start in the minutes field,
  // exactly like the Spielzeit sheet, so the official can type mm:ss at once.
  useEffect(() => {
    minutesRef.current?.focus({ preventScroll: true });
    minutesRef.current?.select();
  }, []);

  /** A tap on a clock field replaces its digits instead of inserting beside them. */
  const selectClock = (event: { currentTarget: HTMLInputElement }): void => {
    event.currentTarget.select();
  };

  const exhausted = used >= perHalf;
  const given = minutes !== "" || secs !== "";
  const invalid =
    Number(minutes) > maxMinutes() || Number(secs) > 59;

  const save = async (): Promise<void> => {
    if (saving.current || posting || disabled || invalid) {
      return;
    }
    if (exhausted && !armed) {
      // Warn + second tap: the circle shows the exhausted state, the dialog
      // states the foul, and only a deliberate second tap records it.
      setArmed(true);
      return;
    }
    saving.current = true;
    setPosting(true);
    setError(null);
    try {
      await onSubmit(given ? clockInput(minutes, secs) : null);
      setStartedAt(Date.now());
    } catch (failure) {
      saving.current = false;
      setPosting(false);
      setError(errorMessage(failure, t("ui:timeout.saveError")));
    } finally {
      setPosting(false);
    }
  };

  if (startedAt !== null) {
    return (
      <Sheet onClose={onClose} title={t("ui:timeout.title", { team: teamName })}>
        <p className="sheetnote">
          {t("ui:timeout.startedNote", { used, perHalf })}
        </p>
        <BreakCountdown
          doneLabel={t("ui:timeout.countdownDone")}
          durationNote={t("ui:timeout.countdownNote", { seconds })}
          label={LABEL.timeout}
          onDone={onClose}
          panelLabel={LABEL.timeout}
          startedAt={startedAt}
          totalSeconds={seconds}
        />
      </Sheet>
    );
  }

  return (
    <Sheet
      busy={posting}
      error={error}
      footer={
        <button
          className="startbtn"
          disabled={posting || invalid || disabled}
          onClick={() => void save()}
          type="button"
        >
          {posting
            ? t("ui:timeout.saving")
            : exhausted && !armed
              ? t("ui:timeout.exhaustedUnarmed")
              : exhausted
                ? t("ui:timeout.exhaustedArmed")
                : t("ui:timeout.take")}
        </button>
      }
      onClose={onClose}
      title={t("ui:timeout.title", { team: teamName })}
    >
      {opponentName === null ||
      onTeam === undefined ? null : (
        <>
          <h3 className="sheetsection">{t("ui:timeout.teamSection")}</h3>
          <div
            aria-label={t("ui:timeout.teamSection")}
            className="seg"
            role="group"
          >
            {[teamName, opponentName].map((team) => (
              <button
                aria-pressed={teamName === team}
                className={teamName === team ? "sel" : undefined}
                disabled={posting}
                key={team}
                onClick={() => onTeam(team)}
                type="button"
              >
                {team}
              </button>
            ))}
          </div>
        </>
      )}
      <TimeoutHistory
        half={half}
        perHalf={perHalf}
        teams={opponentName === null ? [teamName] : [teamName, opponentName]}
        timeouts={timeouts}
      />
      {exhausted ? (
        <p className="sheetwarn" role="alert">
          {t("ui:timeout.exhaustedWarning")}
          {armed ? ` ${t("ui:timeout.exhaustedConfirm")}` : ""}
        </p>
      ) : null}

      <h3 className="sheetsection">{t("ui:timeout.clockSection")}</h3>
      <div className="timefields">
        <div className="sheetfield">
          <label className="sheetlabel" htmlFor="timeout-minutes">
            {t("ui:timeout.minutes")}
          </label>
          <input
            autoComplete="off"
            className="sheetinput sheetinput-clock"
            disabled={posting}
            id="timeout-minutes"
            inputMode="numeric"
            maxLength={2}
            onChange={(event) => {
              const digits = clockDigits(event.target.value);
              setMinutes(digits);
              setArmed(false);
              // Two digits are the whole minutes field: hand over to seconds
              // so nobody has to reach for the second box.
              if (digits.length === 2) {
                secondsRef.current?.focus({ preventScroll: true });
              }
            }}
            onClick={selectClock}
            onFocus={selectClock}
            pattern="[0-9]*"
            placeholder="00"
            ref={minutesRef}
            type="text"
            value={minutes}
          />
        </div>
        <span aria-hidden="true" className="timesep">
          :
        </span>
        <div className="sheetfield">
          <label className="sheetlabel" htmlFor="timeout-seconds">
            {t("ui:timeout.seconds")}
          </label>
          <input
            autoComplete="off"
            className="sheetinput sheetinput-clock"
            disabled={posting}
            id="timeout-seconds"
            inputMode="numeric"
            maxLength={2}
            onChange={(event) => {
              setSecs(clockDigits(event.target.value));
              setArmed(false);
            }}
            onClick={selectClock}
            onFocus={selectClock}
            pattern="[0-9]*"
            placeholder="00"
            ref={secondsRef}
            type="text"
            value={secs}
          />
        </div>
      </div>
      {invalid ? (
        <p className="sheetwarn" role="alert">
          {t("ui:timeout.invalid")}
        </p>
      ) : null}
      <p className="sheetnote">
        {t("ui:timeout.clockNote")}
      </p>
    </Sheet>
  );
}
