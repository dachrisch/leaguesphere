import { useTranslation } from "react-i18next";

import type { Gameday } from "../api/types";
import Screen from "../components/Screen";
import type { TagVariant } from "../components/tag";
import { activeLocale, t as translate } from "../i18n/translate";

interface GamedayListProps {
  gamedays: Gameday[];
  onSelect: (gameday: Gameday) => void;
  /** ISO `YYYY-MM-DD`; defaults to the device's today. */
  today?: string;
  /** Header chrome owned by the flow (Task 21). */
  onBack?: () => void;
  onLogout?: () => void;
}

export interface DayTag {
  variant: TagVariant;
  label: string;
}

/** The active language's short weekday/day/month format. */
function dateFormat(): Intl.DateTimeFormat {
  return new Intl.DateTimeFormat(activeLocale(), {
    weekday: "short",
    day: "2-digit",
    month: "short",
  });
}

/** Today as `YYYY-MM-DD` in the device's timezone (matches the API dates). */
function todayIso(): string {
  const now = new Date();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${now.getFullYear()}-${month}-${day}`;
}

/**
 * Render an API date (`YYYY-MM-DD`) as `Mo., 26. Okt.` in German and
 * `Mon 26 Oct` in English. Parsed by hand so the UTC midnight of
 * `new Date("2026-10-26")` cannot slip to the previous day in a
 * negative-offset timezone. Impossible calendar dates (e.g. `2026-02-31`)
 * and unexpected formats fall back to the raw value.
 */
export function formatGamedayDate(value: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (match === null) {
    return value;
  }
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const date = new Date(year, month - 1, day);
  if (
    date.getFullYear() !== year ||
    date.getMonth() !== month - 1 ||
    date.getDate() !== day
  ) {
    return value;
  }
  return dateFormat().format(date);
}

/**
 * Status tag of a gameday card.
 *
 * The gameday payload has no game counts and no per-game status, so the
 * lifecycle status is all that can honestly drive the tag: a gameday marked
 * IN_PROGRESS is running, COMPLETED is finished, a future date is upcoming and
 * anything else is open. `soon` only shows up for demo/staging data — the
 * server filters the list to today, but a fixture payload can carry a later
 * date.
 */
export function gamedayTag(gameday: Gameday, today: string): DayTag {
  if (gameday.status === "IN_PROGRESS") {
    return { variant: "live", label: translate("ui:tag.live") };
  }
  if (gameday.status === "COMPLETED") {
    return { variant: "done", label: translate("ui:tag.done") };
  }
  if (gameday.date > today) {
    return { variant: "soon", label: translate("ui:tag.soon") };
  }
  return { variant: "open", label: translate("ui:tag.open") };
}

export default function GamedayList({
  gamedays,
  onSelect,
  today,
  onBack,
  onLogout,
}: GamedayListProps) {
  const { t } = useTranslation();
  // One clock read per render: the header, the tags and the "today" default
  // must agree even if the render straddles midnight.
  const todayDate = today ?? todayIso();
  const sub = t("ui:gamedayList.today", {
    date: formatGamedayDate(todayDate),
  });
  const countLabel = t("ui:gamedayList.count", { count: gamedays.length });

  return (
    <Screen
      onBack={onBack}
      onLogout={onLogout}
      sub={sub}
      title={t("ui:gamedayList.title")}
    >
      {gamedays.length === 0 ? (
        <div className="empty-state" role="status">
          <h2 className="empty-title">{t("ui:gamedayList.emptyTitle")}</h2>
          <p className="empty-text">
            {t("ui:gamedayList.emptyText")}
          </p>
        </div>
      ) : (
        <>
          <p className="vhint">{countLabel}</p>
          <ul className="day-list">
            {gamedays.map((gameday) => {
              const tag = gamedayTag(gameday, todayDate);
              return (
                <li key={gameday.id}>
                  <button
                    aria-label={t("ui:gamedayList.card", {
                      name: gameday.name,
                      date: formatGamedayDate(gameday.date),
                      league: gameday.league_display,
                      tag: tag.label,
                    })}
                    className="day-card"
                    onClick={() => onSelect(gameday)}
                    type="button"
                  >
                    <span className="day-head">
                      <span className="day-name">{gameday.name}</span>
                      <span className={`tag tag-${tag.variant}`}>
                        {tag.label}
                      </span>
                    </span>
                    <span className="day-meta">
                      {t("ui:gamedayList.meta", {
                        date: formatGamedayDate(gameday.date),
                        start: gameday.start,
                        league: gameday.league_display,
                      })}
                    </span>
                    {gameday.address ? (
                      <span className="day-address">{gameday.address}</span>
                    ) : null}
                  </button>
                </li>
              );
            })}
          </ul>
          <p className="vnote">
            {t("ui:gamedayList.note")}
          </p>
        </>
      )}
    </Screen>
  );
}
