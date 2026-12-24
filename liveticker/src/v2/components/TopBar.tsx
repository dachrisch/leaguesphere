import { useTranslation } from "react-i18next";

import type { Game } from "../types";
import { CalendarButton } from "./CalendarButton";
import { ShareButton } from "./ShareButton";

interface TopBarProps {
  league: string;
  gamedayName: string;
  liveCount: number;
  /** Render the header share only when no game detail is open. */
  shareGame: Game | null;
  /** Share the ticker gameday page when there is no game to share (cancelled). */
  shareGamedayHref?: string;
  /** Absolute .ics URL of the gameday's calendar feed. */
  calendarHref: string;
  /** Formatted gameday date, or "" when missing. */
  date: string;
  /** Venue address, or "" when missing. */
  venue: string;
  gameCount: number;
  /** Absolute URL of the gameday schedule page. */
  scheduleHref: string;
}

/** Glue the separator to the first word of the following item; the rest
 *  stays wrappable (a long venue address must still break across lines). */
function DetailPart({ text, first }: { text: string; first: boolean }) {
  if (first) return <>{text}</>;
  const [head, ...tail] = text.split(" ");
  const rest = tail.join(" ");
  return (
    <>
      {" "}
      <span className="lt-meta-nowrap">· {head}</span>
      {rest ? ` ${rest}` : null}
    </>
  );
}

/** League/title with gameday actions, then date · venue · game count · schedule link below. */
export function TopBar({
  league,
  gamedayName,
  liveCount,
  shareGame,
  shareGamedayHref,
  calendarHref,
  date,
  venue,
  gameCount,
  scheduleHref,
}: TopBarProps) {
  const { t } = useTranslation();
  const details = [
    date,
    venue,
    t("ui:topbar.gameCount", { count: gameCount }),
  ].filter(Boolean);

  return (
    <header className="lt-topbar">
      <div className="lt-topbar-row">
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
        {shareGame ? (
          <ShareButton game={shareGame} />
        ) : shareGamedayHref ? (
          <ShareButton url={shareGamedayHref} />
        ) : null}
        <CalendarButton url={calendarHref} />
      </div>
      {details.length > 0 && (
        <p className="lt-topbar-meta">
          {details.map((detail, index) => (
            <DetailPart key={`${index}-${detail}`} text={detail} first={index === 0} />
          ))}{" "}
          <span className="lt-meta-nowrap">
            {"· "}
            <a className="lt-topbar-schedule" href={scheduleHref}>
              {t("ui:tabs.schedule")}
            </a>
          </span>
        </p>
      )}
    </header>
  );
}
