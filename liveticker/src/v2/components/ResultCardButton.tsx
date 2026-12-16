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
 * browser can share files, otherwise the card URL is copied for pasting.
 * "Karte öffnen" is a real link on purpose -- opening a window after an
 * ``await`` is what popup blockers stop.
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
      <a
        className="lt-card-open"
        href={url}
        target="_blank"
        rel="noopener"
        aria-label="Ergebnis-Karte öffnen"
      >
        Karte öffnen
      </a>
      <p className="lt-card-share-status" role="status" aria-live="polite">
        {status}
      </p>
    </div>
  );
}
