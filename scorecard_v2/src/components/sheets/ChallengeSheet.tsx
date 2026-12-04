import { useRef, useState } from "react";
import { WIRE } from "../../app/vocabulary";

import type { GameLogEventInput } from "../../api/types";
import { MAX_CHALLENGE_TEXT } from "../../app/limits";
import { errorMessage } from "./errors";
import Sheet from "./Sheet";

/**
 * The challenge row, exactly as the event store takes it.
 *
 * The text is optional — the official may just tap it — and it is the row's
 * visible detail, so the ticker and the report say what was challenged.
 */
export function challengeEvent(text: string): GameLogEventInput {
  const trimmed = text.trim().slice(0, MAX_CHALLENGE_TEXT);
  return trimmed === ""
    ? { name: WIRE.challenge }
    : { name: WIRE.challenge, input: trimmed };
}

interface ChallengeSheetProps {
  teamName: string;
  onSubmit: (event: GameLogEventInput) => Promise<void>;
  onClose: () => void;
  /** Back to the popup this one was opened from. */
  onBack?: () => void;
}

/** A coach's challenge: one tap can be enough, the reason is optional. */
export default function ChallengeSheet({
  teamName,
  onSubmit,
  onClose,
  onBack,
}: ChallengeSheetProps) {
  const [text, setText] = useState("");
  const [posting, setPosting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Two synchronous taps must not both write a challenge.
  const saving = useRef(false);

  const save = async (): Promise<void> => {
    if (saving.current) { // pragma: no branch -- the save button is disabled while a write is in flight
      return;
    }
    saving.current = true;
    setPosting(true);
    setError(null);
    try {
      await onSubmit(challengeEvent(text));
      onClose();
    } catch (failure) {
      saving.current = false;
      setPosting(false);
      setError(
        errorMessage(
          failure,
          "Die Challenge konnte nicht gespeichert werden. Bitte erneut versuchen.",
        ),
      );
    }
  };

  return (
    <Sheet
      busy={posting}
      error={error}
      footer={
        <button
          className="startbtn"
          disabled={posting}
          onClick={() => void save()}
          type="button"
        >
          {posting ? "Speichern …" : "Challenge speichern"}
        </button>
      }
      onBack={onBack}
      onClose={onClose}
      title={`Challenge · ${teamName}`}
    >
      <p className="sheetnote">
        Der Text ist optional – er steht später im Spielverlauf und im Ticker.
      </p>
      <div className="sheetfield">
        <label className="sheetlabel" htmlFor="challenge-text">
          Was wird gechallenget? (optional)
        </label>
        <input
          autoComplete="off"
          className="sheetinput"
          disabled={posting}
          id="challenge-text"
          maxLength={MAX_CHALLENGE_TEXT}
          onChange={(event) =>
            setText(event.target.value.slice(0, MAX_CHALLENGE_TEXT))
          }
          type="text"
          value={text}
        />
      </div>
      <p className="sheetnote">
        {text.length}/{MAX_CHALLENGE_TEXT}
      </p>
    </Sheet>
  );
}
