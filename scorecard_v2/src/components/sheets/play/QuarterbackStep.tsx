import QuarterbackPick from "../../QuarterbackPick";
import type { PlaySheetState } from "./usePlaySheet";

/** The passer: alone on an interception, with the receiver otherwise. */
export function QuarterbackStep({ play }: { play: PlaySheetState }) {
  const {
    qb,
    setQb,
    posting,
    step,
    goNext,
    qbMissing,
    roster,
    side,
  } = play;
  return (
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
  );
}
