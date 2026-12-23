import { useTranslation } from "react-i18next";

import { gameDataTier } from "../dataTier";
import { halftimeLabel, teamDisplayName } from "../format";
import { gameStats, type TeamGameStats } from "../gameStats";
import type { Game } from "../types";

interface StatistikTabProps {
  game: Game;
}

/** The game detail's Statistik tab: a result-only game gets a placeholder,
 *  any other tier gets the half-by-half score plus each team's first-down,
 *  penalty, turnover and timeout counts. */
export function StatistikTab({ game }: StatistikTabProps) {
  const { t } = useTranslation();

  if (gameDataTier(game) === "result") {
    return <p>{t("ui:tabs.statsEmpty")}</p>;
  }

  const halves = halftimeLabel(game.home, game.away, game.status);
  const stats = gameStats(game);
  const homeName = teamDisplayName(game.home);
  const awayName = teamDisplayName(game.away);

  const columns: { key: keyof TeamGameStats; label: string }[] = [
    { key: "firstDowns", label: t("ui:tabs.statFirstDowns") },
    { key: "penalties", label: t("ui:tabs.statPenalties") },
    { key: "turnovers", label: t("ui:tabs.statTurnovers") },
    { key: "timeouts", label: t("ui:tabs.statTimeouts") },
  ];

  const renderRow = (name: string, teamStats: TeamGameStats) => (
    <tr key={name}>
      <td>{name}</td>
      {columns.map(({ key }) => (
        <td key={key}>{teamStats[key]}</td>
      ))}
    </tr>
  );

  return (
    <div className="lt-events-card">
      <p className="lt-stats-halves">{halves}</p>
      <table className="lt-stats-table" aria-label={t("ui:tabs.statsAria")}>
        <thead>
          <tr>
            <th scope="col">
              <span className="lt-sr">{t("ui:scoreboard.team")}</span>
            </th>
            {columns.map(({ key, label }) => (
              <th key={key} scope="col">
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {renderRow(homeName, stats.home)}
          {renderRow(awayName, stats.away)}
        </tbody>
      </table>
    </div>
  );
}
