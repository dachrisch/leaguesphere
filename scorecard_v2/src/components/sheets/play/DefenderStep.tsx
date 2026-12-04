import JerseyPicker from "../../JerseyPicker";
import type { PlaySheetState } from "./usePlaySheet";

/** The tackler, or the defender who deflected an incomplete pass. */
export function DefenderStep({ play, opponentName }: { play: PlaySheetState; opponentName: string }) {
  const {
    type,
    result,
    defender,
    setDefender,
    posting,
    defenders,
    goNext,
  } = play;
  return (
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
  );
}
