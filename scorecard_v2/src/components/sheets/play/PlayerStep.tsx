import JerseyPicker from "../../JerseyPicker";
import type { PlaySheetState } from "./usePlaySheet";

/** The play's own jersey: receiver, runner or the sacked passer. */
export function PlayerStep({ play }: { play: PlaySheetState }) {
  const {
    type,
    result,
    jersey,
    setJersey,
    posting,
    players,
    step,
    goNext,
  } = play;
  return (
    <>
      <h3 className="sheetsection">
        {type === "sack" || result === "sack"
          ? "Trikotnummer (Sack)"
          : step === "qbplayer"
            ? "Trikotnummer (Passempfänger, optional)"
            : "Trikotnummer (optional)"}
      </h3>
      <JerseyPicker
        disabled={posting}
        groupLabel="Trikotnummer"
        label="Trikot"
        onChange={setJersey}
        onPick={goNext}
        optionalLabel="Ohne Nummer"
        players={players}
        value={jersey}
      />
    </>
  );
}
