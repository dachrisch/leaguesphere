import { useTranslation } from "react-i18next";

import type { PenaltyNextDown } from "../../../app/drive";
import { NEXT_DOWN_LABELS, nextDownLabel } from "./catalogue";
import type { PenaltySheetState } from "./usePenaltySheet";

/** The yardage, the spot it leaves, and the down that follows. */
export function PenaltyYardage({ penalty }: { penalty: PenaltySheetState }) {
  const { t } = useTranslation();
  const {
    posting,
    geometry,
    yardageText,
    yardageLoss,
    setYardageLoss,
    changeYardage,
    yardageTooLong,
    yardage,
    spotAfter,
    nextDown,
    setNextDown,
  } = penalty;
  return (
    <>
      <h3 className="sheetsection">{t("ui:penalty.yardage.heading")}</h3>
      <div
        aria-label={t("ui:penalty.yardage.directionGroup")}
        className="seg"
        role="group"
      >
        <button
          aria-pressed={!yardageLoss}
          className={!yardageLoss ? "sel" : undefined}
          disabled={posting}
          onClick={() => setYardageLoss(false)}
          type="button"
        >
          {t("ui:penalty.yardage.gain")}
        </button>
        <button
          aria-pressed={yardageLoss}
          className={yardageLoss ? "sel" : undefined}
          disabled={posting}
          onClick={() => setYardageLoss(true)}
          type="button"
        >
          {t("ui:penalty.yardage.loss")}
        </button>
      </div>
      <div className="sheetfield">
        <label className="sheetlabel" htmlFor="penalty-yards">
          {t("ui:penalty.yardage.yardsLabel", { max: geometry.fieldLength })}
        </label>
        <input
          autoComplete="off"
          className="sheetinput sheetinput-num"
          disabled={posting}
          id="penalty-yards"
          inputMode="decimal"
          onChange={(event) => changeYardage(event.target.value)}
          onFocus={(event) => event.target.select()}
          pattern="[0-9.,]*"
          type="text"
          value={yardageText}
        />
      </div>
      {yardageTooLong ? (
        <p className="sheetwarn" role="alert">
          {t("ui:penalty.yardage.tooLong", { max: geometry.fieldLength })}
        </p>
      ) : spotAfter === null ? null : (
        <p className="sheetnote">
          {t("ui:penalty.yardage.spotAfter", { spot: spotAfter })}
          {yardage !== null && Math.abs(yardage) > 0
            ? ` ${t("ui:penalty.yardage.halving")}`
            : ""}
        </p>
      )}

      <h3 className="sheetsection">{t("ui:penalty.yardage.nextDownHeading")}</h3>
      <div
        aria-label={t("ui:penalty.yardage.nextDownGroup")}
        className="seg seg-three"
        role="group"
      >
        {(Object.keys(NEXT_DOWN_LABELS) as PenaltyNextDown[]).map((value) => (
          <button
            aria-pressed={nextDown === value}
            className={nextDown === value ? "sel" : undefined}
            disabled={posting}
            key={value}
            onClick={() => setNextDown(value)}
            type="button"
          >
            {nextDownLabel(value)}
          </button>
        ))}
      </div>
    </>
  );
}
