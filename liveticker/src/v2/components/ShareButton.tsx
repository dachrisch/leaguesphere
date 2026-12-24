import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { gameShareTitle, shareLink } from "../share";
import type { Game } from "../types";

interface ShareButtonProps {
  game?: Game | null;
  /** Explicit share URL (e.g. the gameday page on a cancelled gameday). */
  url?: string;
}

/** Header share for gamedays without an open game: a transient copy toast. */
export function ShareButton({ game = null, url }: ShareButtonProps) {
  const { t } = useTranslation();
  const [toast, setToast] = useState("");

  useEffect(() => {
    if (!toast) return undefined;
    const timer = window.setTimeout(() => setToast(""), 2500);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const share = async () => {
    const outcome = await shareLink(
      game,
      gameShareTitle(game, t("ui:topbar.default")),
      url,
    );
    if (outcome === "copied") {
      setToast(t("ui:share.copied"));
    } else if (outcome === "failed") {
      setToast(t("ui:share.failed"));
    } else {
      setToast("");
    }
  };

  return (
    <div className="lt-share lt-share-icon">
      {toast && (
        <span className="lt-share-toast" role="status" aria-live="polite">
          {toast}
        </span>
      )}
      <button
        type="button"
        className="lt-action-trigger"
        aria-label={t("ui:share.button")}
        title={t("ui:share.button")}
        onClick={() => void share()}
      >
        <svg
          className="lt-action-glyph"
          viewBox="0 0 24 24"
          aria-hidden="true"
          focusable="false"
        >
          <path
            d="M12 3v12m0-12 4 4m-4-4L8 7M5 12v7a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-7"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </button>
    </div>
  );
}
