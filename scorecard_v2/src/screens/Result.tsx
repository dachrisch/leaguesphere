import { useTranslation } from "react-i18next";

import type { Game, GameLog, GameLogTeam } from "../api/types";
import EventLog, { logRows } from "../components/EventLog";
import FinalScore from "../components/FinalScore";
import Screen from "../components/Screen";

interface ResultScreenProps {
  game: Game;
  log: GameLog;
  /** Start again — the state machine returns to the game list. */
  onDone: () => void;
  /** Header chrome owned by the flow. */
  onLogout?: () => void;
}

/** The log name wins; the game row fills in for an unresolved placeholder. */
function teamName(team: GameLogTeam, fallback: string | null): string {
  const name = team.name?.trim() || fallback?.trim() || "";
  return name === "" ? "–" : name;
}

/**
 * Confirmation after the result was accepted.
 *
 * The screen only exists behind a successful `PUT /finalize` (Task 21 owns that
 * state machine): it reads the final and half-time scores from the log the
 * server answered with and offers nothing but the way back. Editing is over —
 * a finished game is read-only everywhere else too.
 */
export default function ResultScreen({
  game,
  log,
  onDone,
  onLogout,
}: ResultScreenProps) {
  const { t } = useTranslation();
  return (
    <Screen
      onLogout={onLogout}
      sub={t("ui:result.sub", {
        home: teamName(log.home, game.home),
        away: teamName(log.away, game.away),
        field: game.field,
      })}
      title={t("ui:result.title")}
    >
      <div className="result">
        <div className="resultdone">
          <span aria-hidden="true" className="resultcheck">
            <svg focusable="false" viewBox="0 0 24 24">
              <path
                d="M4 12.5l5.2 5.2L20 6.8"
                fill="none"
                stroke="currentColor"
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth="2.4"
              />
            </svg>
          </span>
          <p className="resulttitle">{t("ui:result.finished")}</p>
          <p className="resulttext">
            {t("ui:result.text")}
          </p>
        </div>

        <FinalScore away={log.away} home={log.home} />

        <p className="resulthint" role="status">
          {t("ui:result.hint")}
        </p>

        {/* Everything the game recorded, in one place: the officials check the
            result against the log before they leave the field. */}
        <EventLog
          away={teamName(log.away, game.away)}
          home={teamName(log.home, game.home)}
          rows={logRows(log)}
        />

        <button className="startbtn" onClick={onDone} type="button">
          {t("ui:result.newGame")}
        </button>
      </div>
    </Screen>
  );
}
