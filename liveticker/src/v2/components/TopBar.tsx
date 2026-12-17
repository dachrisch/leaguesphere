import { useTranslation } from "react-i18next";

import type { Game } from "../types";
import { ShareButton } from "./ShareButton";

interface TopBarProps {
  league: string;
  gamedayName: string;
  liveCount: number;
  shareGame: Game | null;
}

/** One compact line: league · gameday, live count, share. */
export function TopBar({
  league,
  gamedayName,
  liveCount,
  shareGame,
}: TopBarProps) {
  const { t } = useTranslation();
  return (
    <header className="lt-topbar">
      <div className="lt-topbar-id">
        <span className="lt-topbar-league">{league || t("ui:topbar.default")}</span>
        <span className="lt-topbar-sep" aria-hidden="true">
          ·
        </span>
        <h2 className="lt-topbar-title">{gamedayName || t("ui:topbar.default")}</h2>
      </div>
      {liveCount > 0 && (
        <span className="lt-live-count">
          <span className="lt-live-dot" aria-hidden="true" />
          {t("ui:topbar.liveCount", { count: liveCount })}
        </span>
      )}
      <ShareButton game={shareGame} variant="icon" />
    </header>
  );
}
