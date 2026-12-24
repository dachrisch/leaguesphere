import { useTranslation } from "react-i18next";

import type { Game } from "../types";
import { tickIdentity } from "../context/LivetickerContext";
import { eventDetail, eventIcon, eventMeta } from "../eventTypes";
import { formatClock, teamDisplayName } from "../format";

/** Tick types that put points on the board (#3038 item 5). */
const scoring = new Set(["touchdown", "extra_point", "overtime_score", "safety"]);

interface EventListProps {
  game: Game;
  allExpanded?: boolean;
  onToggleAll?: () => void;
  highlighted?: ReadonlySet<string>;
}

/** Stable list keys: a new tick shifts every index, and index keys would make
 *  React replace the whole list -- which also makes screen readers re-announce
 *  every unchanged event on each snapshot. */
function tickKeys(ticks: Game["ticks"]): string[] {
  const seen = new Map<string, number>();
  return ticks.map((tick) => {
    const identity = tickIdentity(tick);
    const occurrence = seen.get(identity) ?? 0;
    seen.set(identity, occurrence + 1);
    return `${identity}#${occurrence}`;
  });
}

export function EventList({
  game,
  allExpanded = false,
  onToggleAll = () => undefined,
  highlighted,
}: EventListProps) {
  const { t } = useTranslation();
  const eventsId = `events-${game.gameId}`;
  const keys = tickKeys(game.ticks);
  const teamFor = (side: "home" | "away" | null): string | null => {
    if (side === "home") return teamDisplayName(game.home);
    if (side === "away") return teamDisplayName(game.away);
    return null;
  };

  return (
    <section className="lt-events-card" aria-label={t("ui:events.title")}>
      <h2>{t("ui:events.title")}</h2>
      {game.ticks.length === 0 ? (
        <p className="lt-empty">{t("ui:events.empty")}</p>
      ) : (
        <ol
          id={eventsId}
          className="lt-events"
          aria-label={t("ui:events.aria")}
          aria-live="polite"
          aria-atomic="false"
        >
          {game.ticks.map((tick, index) => {
            const team = teamFor(tick.team);
            const meta = eventMeta(tick.type);
            const Icon = eventIcon(tick.type);
            const detail = meta.label ? eventDetail(tick.text) : "";
            const isNew = highlighted?.has(
              `${game.gameId}:${tickIdentity(tick)}`,
            );
            const classes = ["lt-event"];
            if (isNew) classes.push("lt-event-new");
            if (scoring.has(tick.type) && tick.team) {
              classes.push(`lt-event-${tick.team}`);
            }
            return (
              <li key={keys[index]} className={classes.join(" ")}>
                <span className="lt-code" aria-label={meta.code}>
                  <Icon />
                </span>
                <div className="lt-event-body">
                  <p className="lt-event-text">{meta.label ?? tick.text}</p>
                  {detail && <p className="lt-event-detail">{detail}</p>}
                  {team && <p className="lt-event-team">{team}</p>}
                </div>
                <time className="lt-event-time">{formatClock(tick.time)}</time>
              </li>
            );
          })}
        </ol>
      )}
      {(allExpanded || game.tick_count > game.ticks.length) && (
        <button
          type="button"
          className="lt-all-events"
          aria-expanded={allExpanded}
          aria-controls={eventsId}
          onClick={onToggleAll}
        >
          <span>
            {allExpanded
              ? t("ui:events.showLess")
              : t("ui:events.showAll", { count: game.tick_count })}
          </span>
          <span className="lt-chevron" aria-hidden="true" />
        </button>
      )}
    </section>
  );
}
