import { useState } from "react";
import { useTranslation } from "react-i18next";

import type { Game } from "../types";
import { gamedayDetailUrl } from "../urlState";
import { EventList } from "./EventList";
import { FieldPositionBar } from "./FieldPositionBar";

type TabKey = "log" | "stats" | "schedule";

const TAB_KEYS: TabKey[] = ["log", "stats", "schedule"];

interface GameTabsProps {
  game: Game;
  allExpanded: boolean;
  onToggleAll: () => void;
  highlighted?: ReadonlySet<string>;
}

/** The game detail's tab shell: Verlauf (today's EventList), Statistik
 *  (stub here -- Task 15 fills in its real content) and Spielplan (a link
 *  to the gameday schedule page). */
export function GameTabs({
  game,
  allExpanded,
  onToggleAll,
  highlighted,
}: GameTabsProps) {
  const { t } = useTranslation();
  const [active, setActive] = useState<TabKey>("log");
  const tabsId = `game-tabs-${game.gameId}`;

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
            {selected && key === "stats" && (
              <p>{t("ui:tabs.statsComingSoon")}</p>
            )}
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
