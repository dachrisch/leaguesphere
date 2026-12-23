import { useTranslation } from "react-i18next";

import type { Game } from "../types";
import { CalendarButton } from "./CalendarButton";
import { ShareButton } from "./ShareButton";

interface TopBarProps {
  league: string;
  gamedayName: string;
  liveCount: number;
  shareGame: Game | null;
  /** Absolute .ics URL of the gameday's calendar feed. */
  calendarHref: string;
}

/** One compact line: league · gameday, live count, calendar, share. */
export function TopBar({
  league,
  gamedayName,
  liveCount,
  shareGame,
  calendarHref,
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
      {shareGame && <ShareButton game={shareGame} />}
      <CalendarButton url={calendarHref} variant="icon" />
    </header>
  );
}
