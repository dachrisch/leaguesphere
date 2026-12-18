import { useTranslation } from "react-i18next";

import { Check } from "../../icons";
import type { PlaySheetState } from "./usePlaySheet";
import { LABEL } from "../../../app/vocabulary";

/** The distance: yards or the end spot, with the down & distance preview. */
export function DistanceStep({ play }: { play: PlaySheetState }) {
  const { t } = useTranslation();
  const {
    type,
    result,
    yardsText,
    loss,
    setLoss,
    distanceMode,
    setDistanceMode,
    endSide,
    setEndSide,
    endYards,
    setEndYards,
    posting,
    distanceTooLong,
    preview,
    changeYards,
  } = play;
  return (
    <>
      <h3 className="sheetsection">
        {result === "safety"
          ? t("ui:play.distance.headingSafety")
          : result === "touchdown"
            ? t("ui:play.distance.headingTouchdown")
            : type === "sack" || result === "sack"
              ? t("ui:play.distance.headingLoss")
              : t("ui:play.distance.headingGainLoss")}
      </h3>
      <div aria-label={t("ui:play.distance.group")} className="seg" role="group">
        <button
          aria-pressed={distanceMode === "yards"}
          className={distanceMode === "yards" ? "sel" : undefined}
          disabled={posting}
          onClick={() => setDistanceMode("yards")}
          type="button"
        >
          {t("ui:play.distance.yards")}
        </button>
        <button
          aria-pressed={distanceMode === "end"}
          className={distanceMode === "end" ? "sel" : undefined}
          disabled={posting || result !== "gain"}
          onClick={() => setDistanceMode("end")}
          type="button"
        >
          {LABEL.field_position}
        </button>
      </div>

      {distanceMode === "yards" ? (
        <>
          <div className="sheetfield">
            <label className="sheetlabel" htmlFor="play-yards">
              {type === "sack" ||
              result === "sack" ||
              result === "safety"
                ? t("ui:play.distance.yardsLabelLoss")
                : t("ui:play.distance.yardsLabelGainLoss")}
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
          <div aria-label={t("ui:play.common.halfGroup")} className="seg" role="group">
            <button
              aria-pressed={endSide === "A"}
              className={endSide === "A" ? "sel" : undefined}
              disabled={posting}
              onClick={() => setEndSide("A")}
              type="button"
            >
              {t("ui:play.common.halfOwn")}
            </button>
            <button
              aria-pressed={endSide === "B"}
              className={endSide === "B" ? "sel" : undefined}
              disabled={posting}
              onClick={() => setEndSide("B")}
              type="button"
            >
              {t("ui:play.common.halfOpponent")}
            </button>
          </div>
          <div className="sheetfield">
            <label className="sheetlabel" htmlFor="play-end">
              {t("ui:play.distance.endLabel")}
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
        <div aria-label={t("ui:play.distance.directionGroup")} className="seg" role="group">
          <button
            aria-pressed={!loss}
            className={!loss ? "sel" : undefined}
            disabled={posting}
            onClick={() => setLoss(false)}
            type="button"
          >
            {t("ui:play.distance.gain")}
          </button>
          <button
            aria-pressed={loss}
            className={loss ? "sel" : undefined}
            disabled={posting}
            onClick={() => setLoss(true)}
            type="button"
          >
            {t("ui:play.distance.loss")}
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
  );
}
