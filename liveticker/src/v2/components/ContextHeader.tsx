import { useTranslation } from "react-i18next";

import type { Game } from "../types";
import { formatBerlinClock, formatClock } from "../format";

interface ContextHeaderProps {
  game: Game;
  showGameday?: boolean;
}

export function ContextHeader({ game, showGameday = true }: ContextHeaderProps) {
  const { t } = useTranslation();
  const parts = [
    game.gameday.address,
    game.field ? t("ui:common.field", { field: game.field }) : null,
    game.stage,
    game.standing,
  ].filter((part): part is string => Boolean(part));

  return (
    <header className="lt-context">
      {showGameday && (
        <>
          <p className="lt-kicker">{game.league || t("ui:topbar.default")}</p>
          <h1>{game.gameday.name || t("ui:topbar.default")}</h1>
        </>
      )}
      <p className="lt-context-meta">
        {parts.join(" · ")}
        <span className="lt-sep"> · </span>
        {t("ui:context.tipoff", {
          time: game.scheduled_at
            ? formatBerlinClock(game.scheduled_at)
            : formatClock(game.time),
        })}
      </p>
    </header>
  );
}
