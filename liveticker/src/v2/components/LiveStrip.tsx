import { useTranslation } from "react-i18next";

import { tickIdentity } from "../context/LivetickerContext";
import type { Game } from "../types";
import { shortTeamName, statusLabel, teamDisplayName } from "../format";

interface LiveStripProps {
  games: Game[];
  /** The selected live game, or null when the page shows something else. */
  selectedId: number | null;
  onSelect: (gameId: number) => void;
  /** ``"<gameId>:<tick identity>"`` keys that just arrived (any game). */
  highlighted?: ReadonlySet<string>;
}

/** Tick types that count as a score for the flash (matches Task 6's set). */
const SCORING = new Set([
  "touchdown",
  "extra_point",
  "overtime_score",
  "safety",
]);

export function LiveStrip({
  games,
  selectedId,
  onSelect,
  highlighted,
}: LiveStripProps) {
  const { t } = useTranslation();
  return (
    <div className="lt-live-strip" role="group" aria-label={t("ui:liveStrip.aria")}>
      {games.map((game) => {
        const active = selectedId !== null && game.gameId === selectedId;
        const flashing = highlighted
          ? game.ticks.some(
              (tick) =>
                SCORING.has(tick.type) &&
                highlighted.has(`${game.gameId}:${tickIdentity(tick)}`),
            )
          : false;
        const className = `lt-live-tab${active ? " lt-live-tab-active" : ""}${
          flashing ? " lt-live-tab-flash" : ""
        }`;
        return (
          <button
            key={game.gameId}
            type="button"
            className={className}
            aria-pressed={active}
            onClick={() => onSelect(game.gameId)}
          >
            <span className="lt-live-field">{t("ui:liveStrip.field", { field: game.field })}</span>
            <span className="lt-live-team">
              {shortTeamName(teamDisplayName(game.home))}
            </span>
            <b className="lt-live-score">
              {game.home.score ?? 0}:{game.away.score ?? 0}
            </b>
            <span className="lt-live-team">
              {shortTeamName(teamDisplayName(game.away))}
            </span>
            <span className="lt-sr">{statusLabel(game.status)}</span>
          </button>
        );
      })}
    </div>
  );
}
