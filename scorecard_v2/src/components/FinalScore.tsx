import { useTranslation } from "react-i18next";

import type { GameLogTeam } from "../api/types";

interface FinalScoreProps {
  home: GameLogTeam;
  away: GameLogTeam;
}

function displayName(team: GameLogTeam): string {
  const name = team.name?.trim();
  return name === undefined || name === "" ? "–" : name;
}

/**
 * The result as a static board: final score and the two halves.
 *
 * Shared by the finalise and the result screen so both show the same numbers,
 * read from the same place — the log payload the server sent, never a sum the
 * client worked out.
 */
export default function FinalScore({ home, away }: FinalScoreProps) {
  const { t } = useTranslation();
  const homeName = displayName(home);
  const awayName = displayName(away);

  return (
    <section aria-label={t("ui:board.scoreGroup")} className="finalboard">
      <p className="finalpair">
        <span className="finalteam finalhome">{homeName}</span>
        <span aria-hidden="true" className="finalpoints">
          {home.score}
          <span className="finalsep">:</span>
          {away.score}
        </span>
        <span className="sr-only">
          {t("ui:board.finalSpoken", {
            home: homeName,
            homeScore: home.score,
            awayScore: away.score,
            away: awayName,
          })}
        </span>
        <span className="finalteam finalaway">{awayName}</span>
      </p>
      <table className="finalhalves">
        <caption className="sr-only">{t("ui:board.halvesCaption")}</caption>
        <thead>
          <tr>
            <th scope="col">{t("ui:board.half")}</th>
            <th scope="col">{t("ui:board.half1Short")}</th>
            <th scope="col">{t("ui:board.half2Short")}</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">{homeName}</th>
            <td>{home.firsthalf.score}</td>
            <td>{home.secondhalf.score}</td>
          </tr>
          <tr>
            <th scope="row">{awayName}</th>
            <td>{away.firsthalf.score}</td>
            <td>{away.secondhalf.score}</td>
          </tr>
        </tbody>
      </table>
    </section>
  );
}
