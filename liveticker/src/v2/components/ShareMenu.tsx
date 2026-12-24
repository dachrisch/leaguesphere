import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { teamDisplayName } from "../format";
import { shareLink, shareResultImage, type ShareOutcome } from "../share";
import type { Game } from "../types";
import { resultCardUrl } from "../urlState";
import { ActionMenu } from "./ActionMenu";

function ShareGlyph() {
  return (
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
  );
}

interface ShareMenuProps {
  game: Game;
}

/**
 * Game actions on the score card: share the deep link, share the result PNG
 * through the Web Share API, or open the card in a new tab (a real link, since
 * a popup opened after ``await`` is blocked). Feedback lives in one status
 * region that stays mounted after the popover closes.
 */
export function ShareMenu({ game }: ShareMenuProps) {
  const { t } = useTranslation();
  // The flip toggles an invisible zero-width character so a repeated copy
  // changes the live region's text and is announced again.
  const [status, setStatus] = useState({ text: "", flip: false });
  const url = resultCardUrl(game.gameId);

  useEffect(() => {
    if (!status.text) return undefined;
    const timer = window.setTimeout(
      () => setStatus({ text: "", flip: false }),
      2500,
    );
    return () => window.clearTimeout(timer);
  }, [status]);

  const report = (outcome: ShareOutcome) => {
    if (outcome === "cancelled") {
      setStatus({ text: "", flip: false });
    } else {
      const text = t(`ui:share.${outcome}`);
      setStatus((previous) => ({ text, flip: !previous.flip }));
    }
  };

  return (
    <div className="lt-share-menu">
      <ActionMenu label={t("ui:share.button")} icon={<ShareGlyph />}>
        <button
          type="button"
          className="lt-action-item"
          onClick={() =>
            void shareLink(
              game,
              t("ui:share.title", {
                home: teamDisplayName(game.home),
                away: teamDisplayName(game.away),
              }),
            ).then(report)
          }
        >
          {t("ui:share.link")}
        </button>
        <button
          type="button"
          className="lt-action-item"
          onClick={() =>
            void shareResultImage(game.gameId, t("resultCard.title")).then(report)
          }
        >
          {t("resultCard.share")}
        </button>
        <a
          className="lt-action-item lt-action-link"
          href={url}
          target="_blank"
          rel="noopener"
          aria-label={t("resultCard.openAria")}
        >
          {t("resultCard.open")}
        </a>
      </ActionMenu>
      <p className="lt-action-status" role="status" aria-live="polite">
        {status.text}
        {status.text && status.flip ? "\u200B" : null}
      </p>
    </div>
  );
}
