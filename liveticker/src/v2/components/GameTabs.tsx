import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import type { Game } from "../types";
import { gamedayDetailUrl } from "../urlState";
import { EventList } from "./EventList";
import { FieldPositionBar } from "./FieldPositionBar";
import { StatistikTab } from "./StatistikTab";

type TabKey = "log" | "stats" | "schedule";

const TAB_KEYS: TabKey[] = ["log", "stats", "schedule"];

interface GameTabsProps {
  game: Game;
  allExpanded: boolean;
  onToggleAll: () => void;
  highlighted?: ReadonlySet<string>;
  /** Backs every tick for this game without touching the "Alle Ereignisse"
   *  UI state -- defaults to a no-op for direct/unit use. */
  onEnsureAllTicks?: () => void;
}

/** The game detail's tab shell: Verlauf (today's EventList), Statistik
 *  (the box-score summary) and Spielplan (a link to the gameday schedule
 *  page). */
export function GameTabs({
  game,
  allExpanded,
  onToggleAll,
  highlighted,
  onEnsureAllTicks = () => undefined,
}: GameTabsProps) {
  const { t } = useTranslation();
  const [active, setActive] = useState<TabKey>("log");
  const tabsId = `game-tabs-${game.gameId}`;

  // The Statistik tab's counts need every tick, not just the default
  // 5-tick window -- otherwise they silently undercount for any game with
  // more than ~5 events (spec 2026-12-23 "Decided"). Ask for the rest as
  // soon as the tab is opened, at most once per game (the ref below tracks
  // which game id has already been requested). Skipped once `allExpanded`
  // is true: the full history was already fetched through the "Alle
  // Ereignisse" control.
  //
  // This deliberately does NOT also fire for every live game on the
  // Verlauf tab (the spec's other half, guarding the field bar's tier
  // classification): `onEnsureAllTicks` feeds the same `allTicksFor` list
  // that both the SSE stream and the poll fetch key off, so asking for a
  // game's full history reconnects the live stream (confirmed by
  // `stream.test.tsx`'s "reconnects with getAllTicksFor when the full
  // history is opened", which treats that reconnect as something only a
  // deliberate "Alle Ereignisse" click should cause). Firing this for every
  // live game as soon as it is shown -- with no user action -- reconnects
  // the stream on every live game view and broke four existing
  // `stream.test.tsx` cases that render a live game and otherwise expect
  // the connection to stay untouched. Closing that gap needs a fetch path
  // that is not wired into the stream's reconnect key; see the final
  // review fix report for 2026-12-23 for the open question.
  const requestedTicksFor = useRef<number | null>(null);
  useEffect(() => {
    if (allExpanded) return;
    if (requestedTicksFor.current === game.gameId) return;
    if (active !== "stats") return;
    requestedTicksFor.current = game.gameId;
    onEnsureAllTicks();
  }, [active, allExpanded, game.gameId, onEnsureAllTicks]);

  const labels: Record<TabKey, string> = {
    log: t("ui:tabs.log"),
    stats: t("ui:tabs.stats"),
    schedule: t("ui:tabs.schedule"),
  };

  return (
    <div className="lt-tabs">
      <nav
        className="lt-tabs-list"
        role="tablist"
        aria-label={t("ui:tabs.aria")}
      >
        {TAB_KEYS.map((key) => {
          const tabId = `${tabsId}-tab-${key}`;
          const panelId = `${tabsId}-panel-${key}`;
          const selected = active === key;
          return (
            <button
              key={key}
              type="button"
              id={tabId}
              role="tab"
              className="lt-tab"
              aria-selected={selected}
              aria-controls={panelId}
              tabIndex={selected ? 0 : -1}
              onClick={() => setActive(key)}
            >
              {labels[key]}
            </button>
          );
        })}
      </nav>
      {TAB_KEYS.map((key) => {
        const tabId = `${tabsId}-tab-${key}`;
        const panelId = `${tabsId}-panel-${key}`;
        const selected = active === key;
        return (
          <div
            key={key}
            id={panelId}
            role="tabpanel"
            aria-labelledby={tabId}
            hidden={!selected}
            tabIndex={0}
          >
            {selected && key === "log" && (
              <>
                <FieldPositionBar game={game} />
                <EventList
                  game={game}
                  allExpanded={allExpanded}
                  onToggleAll={onToggleAll}
                  highlighted={highlighted}
                />
              </>
            )}
            {selected && key === "stats" && <StatistikTab game={game} />}
            {selected && key === "schedule" && (
              <a href={gamedayDetailUrl(game.gameday.id)}>
                {t("ui:tabs.scheduleLink")}
              </a>
            )}
          </div>
        );
      })}
    </div>
  );
}
