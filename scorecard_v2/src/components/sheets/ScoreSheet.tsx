import { useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import type { ScoreInput } from "../../api/score";
import { errorMessage } from "./errors";
import Sheet from "./Sheet";

/** One side of the board as the score sheet shows it. */
export interface ScoreSide {
  name: string;
  /** Current total (`firsthalf + secondhalf`). */
  score: number;
  /** Stored first-half score. */
  firsthalf: number;
}

interface ScoreSheetProps {
  home: ScoreSide;
  away: ScoreSide;
  /** The half the official is in. */
  half: 1 | 2;
  onSubmit: (input: ScoreInput) => Promise<void>;
  onClose: () => void;
}

function enteredValue(raw: string): number | null {
  return /^\d+$/.test(raw.trim()) ? Number(raw) : null;
}

/**
 * Enter the exact current score.
 *
 * In the first half the entry is the first-half score; in the second half it
 * is the cumulative total and the backend derives the second-half points. The
 * preview shows the split before saving. Online only: a score set replaces
 * state and must not race the offline outbox.
 */
export default function ScoreSheet({
  home,
  away,
  half,
  onSubmit,
  onClose,
}: ScoreSheetProps) {
  const { t } = useTranslation();
  const homeId = useId();
  const awayId = useId();
  const [homeText, setHomeText] = useState(String(home.score));
  const [awayText, setAwayText] = useState(String(away.score));
  const [posting, setPosting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const saving = useRef(false);
  const online =
    typeof navigator === "undefined" ? true : navigator.onLine !== false; // pragma: no branch -- SSR has no navigator // pragma: no branch -- jsdom always has navigator

  const homeEntered = enteredValue(homeText);
  const awayEntered = enteredValue(awayText);
  const homeTooLow =
    half === 2 && homeEntered !== null && homeEntered < home.firsthalf;
  const awayTooLow =
    half === 2 && awayEntered !== null && awayEntered < away.firsthalf;
  const complete = homeEntered !== null && awayEntered !== null;
  const ready = online && complete && !homeTooLow && !awayTooLow && !posting;

  const homeFh = half === 1 ? (homeEntered ?? 0) : home.firsthalf;
  const awayFh = half === 1 ? (awayEntered ?? 0) : away.firsthalf;
  const homeSh =
    half === 1 ? home.score - home.firsthalf : (homeEntered ?? 0) - homeFh;
  const awaySh =
    half === 1 ? away.score - away.firsthalf : (awayEntered ?? 0) - awayFh;

  const save = async (): Promise<void> => {
    if (saving.current || !ready) { // pragma: no branch -- the save button is disabled while a write is in flight
      return;
    }
    saving.current = true;
    setPosting(true);
    setError(null);
    try {
      await onSubmit({ half, home: homeEntered!, away: awayEntered! });
      onClose();
    } catch (failure) {
      saving.current = false;
      setPosting(false);
      setError(errorMessage(failure, t("ui:score.saveError")));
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
          {posting ? t("ui:score.saving") : t("ui:score.save")}
        </button>
      }
      onClose={onClose}
      title={t("ui:score.title")}
    >
      <p className="sheetnote">
        {half === 1 ? t("ui:score.noteHalf1") : t("ui:score.noteHalf2")}
      </p>
      <div className="scorefields">
        <div className="sheetfield">
          <label className="sheetlabel" htmlFor={homeId}>
            {home.name}
          </label>
          <input
            aria-label={home.name}
            autoComplete="off"
            className="sheetinput sheetinput-num"
            disabled={posting}
            id={homeId}
            inputMode="numeric"
            onChange={(event) => setHomeText(event.target.value)}
            pattern="[0-9]*"
            type="text"
            value={homeText}
          />
        </div>
        <div className="sheetfield">
          <label className="sheetlabel" htmlFor={awayId}>
            {away.name}
          </label>
          <input
            aria-label={away.name}
            autoComplete="off"
            className="sheetinput sheetinput-num"
            disabled={posting}
            id={awayId}
            inputMode="numeric"
            onChange={(event) => setAwayText(event.target.value)}
            pattern="[0-9]*"
            type="text"
            value={awayText}
          />
        </div>
      </div>
      {homeTooLow ? (
        <p className="sheetwarn" role="alert">
          {t("ui:score.tooLow", {
            team: home.name,
            min: home.firsthalf,
          })}
        </p>
      ) : null}
      {awayTooLow ? (
        <p className="sheetwarn" role="alert">
          {t("ui:score.tooLow", {
            team: away.name,
            min: away.firsthalf,
          })}
        </p>
      ) : null}
      {online ? null : (
        <p className="sheetnote">{t("ui:score.onlineOnly")}</p>
      )}
      <p className="sheetnote">
        {t("ui:score.preview", {
          homeFh,
          awayFh,
          homeSh,
          awaySh,
          home: homeFh + homeSh,
          away: awayFh + awaySh,
        })}
      </p>
    </Sheet>
  );
}
