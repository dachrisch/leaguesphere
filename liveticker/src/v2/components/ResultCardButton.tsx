import { useState } from "react";
import { useTranslation } from "react-i18next";

import { copyText } from "../clipboard";
import { resultCardUrl } from "../urlState";

interface ResultCardButtonProps {
  gameId: number;
}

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
 * ``await`` is what popup blockers stop. Labels come from the ui catalog.
 */
export function ResultCardButton({ gameId }: ResultCardButtonProps) {
  const { t } = useTranslation();
  const [status, setStatus] = useState("");
  const url = resultCardUrl(gameId);

  const share = async () => {
    setStatus("");
    const file = await loadCardFile(url, gameId);
    if (file !== null && navigator.canShare?.({ files: [file] })) {
      try {
        await navigator.share({ files: [file], title: t("resultCard.title") });
        return;
      } catch (reason) {
        if (reason instanceof DOMException && reason.name === "AbortError") {
          return;
        }
      }
    }
    const copied = await copyText(url);
    setStatus(copied ? t("share.copied") : t("share.failed"));
  };

  return (
    <div className="lt-card-share">
      <button
        type="button"
        className="lt-card-share-button"
        onClick={() => void share()}
      >
        {t("resultCard.share")}
      </button>
      <a
        className="lt-card-open"
        href={url}
        target="_blank"
        rel="noopener"
        aria-label={t("resultCard.openAria")}
      >
        {t("resultCard.open")}
      </a>
      <p className="lt-card-share-status" role="status" aria-live="polite">
        {status}
      </p>
    </div>
  );
}
