import { Check } from "../../icons";
import type { PlaySheetState } from "./usePlaySheet";
import { LABEL } from "../../../app/vocabulary";

/** The distance: yards or the end spot, with the down & distance preview. */
export function DistanceStep({ play }: { play: PlaySheetState }) {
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
  );
}
