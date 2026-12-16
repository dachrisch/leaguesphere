import { useState } from "react";

import { copyText } from "../clipboard";
import { resultCardUrl } from "../urlState";

interface ResultCardButtonProps {
  gameId: number;
}

const CARD_TITLE = "Ergebnis-Karte · Liveticker";

/** Fetch the card so the share sheet can attach the actual image. */
async function loadCardFile(url: string, gameId: number): Promise<File | null> {
  try {
    const response = await fetch(url);
    if (!response.ok) return null;
    const blob = await response.blob();
    return new File([blob], `ergebnis-karte-${gameId}.png`, {
      type: "image/png",
    });
  } catch {
    return null;
  }
}

/**
 * Share the game's result card: the PNG through the Web Share API when the
 * browser can share files, otherwise the card is opened and its URL copied so
 * it can be pasted anywhere.
 */
export function ResultCardButton({ gameId }: ResultCardButtonProps) {
  const [status, setStatus] = useState("");
  const url = resultCardUrl(gameId);

  const share = async () => {
    setStatus("");
    const file = await loadCardFile(url, gameId);
    if (file !== null && navigator.canShare?.({ files: [file] })) {
      try {
        await navigator.share({ files: [file], title: CARD_TITLE });
        return;
      } catch (reason) {
        if (reason instanceof DOMException && reason.name === "AbortError") {
          return;
        }
      }
    }
    window.open(url, "_blank", "noopener");
    setStatus((await copyText(url)) ? "Link kopiert" : "Teilen fehlgeschlagen");
  };

  return (
    <div className="lt-card-share">
      <button
        type="button"
        className="lt-card-share-button"
        onClick={() => void share()}
      >
        Ergebnis-Karte teilen
      </button>
      <p className="lt-card-share-status" role="status" aria-live="polite">
        {status}
      </p>
    </div>
  );
}
