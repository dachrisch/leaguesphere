import { useTranslation } from "react-i18next";

import type {
  Game,
  GameLog,
  GameSetup,
  Official,
  TeamOfficial,
} from "../api/types";
import { directionFromWire } from "./DirectionText";

interface GameInfoProps {
  game: Game;
  log: GameLog;
  setup: GameSetup | null;
  officials: Official[] | null;
  officialsUnavailable: boolean;
  people: TeamOfficial[];
}

function teamName(name: string | null): string {
  return name?.trim() || "–";
}

/** The coin toss uses the same current and legacy values as the start form. */
function tossWinner(
  setup: GameSetup | null,
  home: string | null,
  away: string | null,
): string {
  const value = setup?.ctResult?.trim().toLowerCase() ?? "";
  if (value === "gewonnen" || value === "won") {
    return teamName(away);
  }
  if (value === "verloren" || value === "lost") {
    return teamName(home);
  }
  if (value === "home") {
    return teamName(home);
  }
  if (value === "away") {
    return teamName(away);
  }
  if (home !== null && value === home.trim().toLowerCase()) {
    return teamName(home);
  }
  if (away !== null && value === away.trim().toLowerCase()) {
    return teamName(away);
  }
  return "–";
}

function direction(setup: GameSetup | null): string {
  return directionFromWire(setup?.direction) ?? "–";
}

function officialName(
  row: Official,
  people: Map<number, TeamOfficial>,
): string {
  if (row.official !== null) {
    const person = people.get(row.official);
    if (person !== undefined) {
      return `${person.first_name} ${person.last_name}`.trim();
    }
  }
  return row.name?.trim() || "–";
}

/** Desktop-only context; every value comes from the loaded game, log or setup. */
export default function GameInfo({
  game,
  log,
  setup,
  officials,
  officialsUnavailable,
  people,
}: GameInfoProps) {
  const { t } = useTranslation();
  const peopleById = new Map(people.map((person) => [person.id, person]));
  const passcheck =
    game.passcheck === true
      ? t("ui:info.passcheckChecked")
      : game.passcheck === false
        ? t("ui:info.passcheckUnchecked")
        : t("ui:info.passcheckUnknown");

  return (
    <aside aria-label={t("ui:info.group")} className="tracking-info">
      <section className="infocard">
        <h2>{t("ui:info.game")}</h2>
        <dl className="infolist">
          <div>
            <dt>{t("ui:info.kickoff")}</dt>
            <dd>
              {t("ui:info.kickoffLine", {
                time: game.scheduled.slice(0, 5) || "–",
                field: game.field,
              })}
            </dd>
          </div>
          <div>
            <dt>{t("ui:info.toss")}</dt>
            <dd>{tossWinner(setup, log.home.name, log.away.name)}</dd>
          </div>
          <div>
            <dt>{t("ui:info.direction")}</dt>
            <dd>{direction(setup)}</dd>
          </div>
          <div>
            <dt>{t("ui:info.passcheck")}</dt>
            <dd>{passcheck}</dd>
          </div>
        </dl>
      </section>

      <section className="infocard">
        <h2>{t("ui:info.officials")}</h2>
        {officials === null ? (
          <p className="infoempty">
            {officialsUnavailable
              ? t("ui:info.officialsUnavailable")
              : t("ui:info.officialsLoading")}
          </p>
        ) : officials.length === 0 ? (
          <p className="infoempty">{t("ui:info.officialsEmpty")}</p>
        ) : (
          <dl className="infolist">
            {officials.map((row) => (
              <div key={row.id}>
                <dt>{row.position}</dt>
                <dd>{officialName(row, peopleById)}</dd>
              </div>
            ))}
          </dl>
        )}
      </section>

      <section className="infocard">
        <h2>{t("ui:info.halves")}</h2>
        <table aria-label={t("ui:info.halves")} className="infohalves">
          <thead>
            <tr>
              <th scope="col">{t("ui:info.team")}</th>
              <th scope="col">{t("ui:board.half1Short")}</th>
              <th scope="col">{t("ui:board.half2Short")}</th>
              <th scope="col">{t("ui:info.total")}</th>
            </tr>
          </thead>
          <tbody>
            {[log.home, log.away].map((team) => (
              <tr key={team.id ?? team.name}>
                <th scope="row">{teamName(team.name)}</th>
                <td>{team.firsthalf.score}</td>
                <td>{team.secondhalf.score}</td>
                <td>{team.score}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </aside>
  );
}
