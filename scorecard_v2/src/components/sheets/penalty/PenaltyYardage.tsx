import type { PenaltyNextDown } from "../../../app/drive";
import { NEXT_DOWN_LABELS } from "./catalogue";
import type { PenaltySheetState } from "./usePenaltySheet";

/** The yardage, the spot it leaves, and the down that follows. */
export function PenaltyYardage({ penalty }: { penalty: PenaltySheetState }) {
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
      <h3 className="sheetsection">Raumgewinn der Strafe (Yards)</h3>
      <div aria-label="Raumrichtung" className="seg" role="group">
        <button
          aria-pressed={!yardageLoss}
          className={!yardageLoss ? "sel" : undefined}
          disabled={posting}
          onClick={() => setYardageLoss(false)}
          type="button"
        >
          Gewinn
        </button>
        <button
          aria-pressed={yardageLoss}
          className={yardageLoss ? "sel" : undefined}
          disabled={posting}
          onClick={() => setYardageLoss(true)}
          type="button"
        >
          Verlust
        </button>
      </div>
      <div className="sheetfield">
        <label className="sheetlabel" htmlFor="penalty-yards">
          Yardage (0–{geometry.fieldLength})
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
          Die Strafe kann höchstens {geometry.fieldLength} Yards betragen.
        </p>
      ) : spotAfter === null ? null : (
        <p className="sheetnote">
          Nach der Strafe: {spotAfter}
          {yardage !== null && Math.abs(yardage) > 0
            ? ` (Halbierung greift, wenn die Distanz kürzer ist)`
            : ""}
        </p>
      )}

      <h3 className="sheetsection">Nächster Versuch</h3>
      <div aria-label="Nächster Versuch" className="seg seg-three" role="group">
        {(Object.keys(NEXT_DOWN_LABELS) as PenaltyNextDown[]).map((value) => (
          <button
            aria-pressed={nextDown === value}
            className={nextDown === value ? "sel" : undefined}
            disabled={posting}
            key={value}
            onClick={() => setNextDown(value)}
            type="button"
          >
            {NEXT_DOWN_LABELS[value]}
          </button>
        ))}
      </div>
    </>
  );
}
