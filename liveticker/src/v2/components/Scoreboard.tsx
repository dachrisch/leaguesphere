import { useTranslation } from "react-i18next";

import { Football } from "../icons";
import type { Game, Team } from "../types";
import {
  formatBerlinClock,
  formatClock,
  halftimeLabel,
  statusLabel,
  teamBadges,
  teamDisplayName,
  teamFormerly,
} from "../format";

interface TeamSideProps {
  team: Team;
  side: "home" | "away";
  finished: boolean;
  badge: string;
}

function TeamSide({ team, side, finished, badge }: TeamSideProps) {
  const { t } = useTranslation();
  const name = teamDisplayName(team);
  const formerly = teamFormerly(team);
  return (
    <div className={`lt-team lt-team-${side}`}>
      {team.logo ? (
        <img className="lt-crest" src={team.logo} alt="" />
      ) : (
        <span className="lt-crest" aria-hidden="true">
          {badge}
        </span>
      )}
      <div>
        <h3 className="lt-team-name">{name}</h3>
        {formerly ? (
          <p className="lt-formerly">
            {t("ui:scoreboard.formerly", { names: formerly })}
          </p>
        ) : null}
        {!finished && team.isInPossession && (
          <p className="lt-possession">
            <Football size={14} />
            {t("ui:scoreboard.possession")}
          </p>
        )}
      </div>
    </div>
  );
}

interface ScoreboardProps {
  game: Game;
}

export function Scoreboard({ game }: ScoreboardProps) {
  const { t } = useTranslation();
  const finished = game.status === "beendet";
  const homeName = teamDisplayName(game.home);
  const awayName = teamDisplayName(game.away);
  const badges = teamBadges(homeName, awayName);
  const halves = halftimeLabel(game.home, game.away, game.status);
  const kickoff = game.scheduled_at
    ? formatBerlinClock(game.scheduled_at)
    : formatClock(game.time);
  const status = finished
    ? t("ui:scoreboard.final")
    : t("ui:scoreboard.live");
  const half = finished ? null : statusLabel(game.status);
  const field = game.field
    ? t("ui:common.field", { field: game.field })
    : null;

  return (
    <section className="lt-board-card" aria-label={t("ui:scoreboard.aria")}>
      <p className={finished ? "lt-board-meta lt-final" : "lt-board-meta"}>
        {!finished && <span className="lt-live-dot" aria-hidden="true" />}
        <span className="lt-meta-status">
          {status}
          {half ? ` · ${half}` : null}
        </span>
        <span className="lt-meta-sep" aria-hidden="true">
          ·
        </span>
        <span className="lt-meta-context">
          {field ? `${field} · ` : null}
          {game.stage ? (
            <span className="lt-meta-stage">{`${game.stage} · `}</span>
          ) : null}
          {t("ui:scoreboard.tipoff", { time: kickoff })}
        </span>
      </p>
      <div className="lt-board">
        <TeamSide
          team={game.home}
          side="home"
          finished={finished}
          badge={badges.home}
        />
        <div className="lt-score">
          <span>{game.home.score ?? 0}</span>
          <span className="lt-colon">:</span>
          <span>{game.away.score ?? 0}</span>
        </div>
        <TeamSide
          team={game.away}
          side="away"
          finished={finished}
          badge={badges.away}
        />
      </div>
      {halves && <p className="lt-halves-line">{halves}</p>}
      {halves && (
        <table className="lt-halves" aria-label={t("ui:scoreboard.halvesAria")}>
          <thead>
            <tr>
              <th scope="col">
                <span className="lt-sr">{t("ui:scoreboard.team")}</span>
              </th>
              <th scope="col">{t("ui:scoreboard.firstShort")}</th>
              <th scope="col">{t("ui:scoreboard.secondShort")}</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>{homeName}</td>
              <td>{game.home.fh ?? "–"}</td>
              <td>{game.home.sh ?? "–"}</td>
            </tr>
            <tr>
              <td>{awayName}</td>
              <td>{game.away.fh ?? "–"}</td>
              <td>{game.away.sh ?? "–"}</td>
            </tr>
          </tbody>
        </table>
      )}
    </section>
  );
}
