import { useState } from "react";
import { useTranslation } from "react-i18next";

import type { Game } from "../types";
import { EventList } from "./EventList";

type TabKey = "log" | "stats" | "schedule";

const TAB_KEYS: TabKey[] = ["log", "stats", "schedule"];

interface GameTabsProps {
  game: Game;
  allExpanded: boolean;
  onToggleAll: () => void;
  highlighted?: ReadonlySet<string>;
}

/** The game detail's tab shell: Verlauf (today's EventList), Statistik and
 *  Spielplan (both stubs here -- Task 9/15 fill in their real content). */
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
      <nav className="lt-tabs-list" role="tablist" aria-label={labels.log}>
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
      <div
        id={`${tabsId}-panel-${active}`}
        role="tabpanel"
        aria-labelledby={`${tabsId}-tab-${active}`}
        tabIndex={0}
      >
        {active === "log" && (
          <EventList
            game={game}
            allExpanded={allExpanded}
            onToggleAll={onToggleAll}
            highlighted={highlighted}
          />
        )}
        {active === "stats" && <p>{t("ui:tabs.statsComingSoon")}</p>}
        {active === "schedule" && null}
      </div>
    </div>
  );
}
