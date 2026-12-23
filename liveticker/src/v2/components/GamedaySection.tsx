import { useTranslation } from "react-i18next";

import type { Game, GamedayGroup, Team } from "../types";
import {
  formatBerlinClock,
  formatBerlinDate,
  halftimeLabel,
  statusLabel,
  teamDisplayName,
} from "../format";
import {
  isDelayed,
  selectAutoGame,
  selectFinishedGames,
  selectLiveGames,
  selectUpcomingGames,
} from "../selectors";
import { calendarUrl } from "../urlState";
import { CalendarButton } from "./CalendarButton";
import { GamedayNoticeBanner } from "./GamedayNoticeBanner";
import { GameDetail } from "./GameDetail";
import { LiveStrip } from "./LiveStrip";
import { NoLive } from "./NoLive";
import { TopBar } from "./TopBar";

interface GamedaySectionProps {
  group: GamedayGroup;
  now: Date;
  selectedId: number | null;
  all: boolean;
  /** Show the automatic pick (first live / last result) until the user chose. */
  autoSelect?: boolean;
  onSelect: (gamedayId: number, gameId: number | null) => void;
  onToggleAll: (gameId: number) => void;
  onEnsureAllTicks: (gameId: number) => void;
  highlighted?: ReadonlySet<string>;
}

const teamName = (team: Team): string => teamDisplayName(team);

function GamedayCard({
  group,
  liveCount,
  calendarHref,
}: {
  group: GamedayGroup;
  liveCount: number;
  calendarHref: string;
}) {
  const { t } = useTranslation();
  const date = group.games[0]?.scheduled_at
    ? formatBerlinDate(group.games[0].scheduled_at)
    : "";
  return (
    <section className="lt-gameday-card" aria-label={t("ui:gameday.aria")}>
      <p className="lt-kicker">{group.league || t("ui:topbar.default")}</p>
      <p className="lt-gameday-card-title">{group.gameday.name || t("ui:topbar.default")}</p>
      <dl>
        {date && (
          <>
            <dt>{t("ui:gameday.date")}</dt>
            <dd>{date}</dd>
          </>
        )}
        {group.gameday.address && (
          <>
            <dt>{t("ui:gameday.venue")}</dt>
            <dd>{group.gameday.address}</dd>
          </>
        )}
        <dt>{t("ui:gameday.games")}</dt>
        <dd>{group.games.length}</dd>
        <dt>{t("ui:gameday.live")}</dt>
        <dd>{liveCount}</dd>
      </dl>
      <CalendarButton url={calendarHref} />
    </section>
  );
}

function NextSection({
  games,
  now,
}: {
  games: Game[];
  now: Date;
}) {
  const { t } = useTranslation();
  if (games.length === 0) return null;
  return (
    <section className="lt-section" aria-label={t("ui:gameday.next")}>
      <h3 className="lt-section-title">{t("ui:gameday.next")}</h3>
      <ul className="lt-upcoming" aria-label={t("ui:gameday.upcomingAria")}>
        {games.map((game) => {
          const delayed = isDelayed(game, now);
          return (
            <li
              key={game.gameId}
              className={
                delayed ? "lt-upcoming-row lt-upcoming-delayed" : "lt-upcoming-row"
              }
            >
              <span className="lt-upcoming-time">
                {formatBerlinClock(game.scheduled_at)}
              </span>
              <span className="lt-upcoming-teams">
                {teamName(game.home)} – {teamName(game.away)}
              </span>
              <span className="lt-upcoming-field">{t("ui:common.field", { field: game.field })}</span>
              {delayed && <span className="lt-delayed-badge">{t("ui:noLive.delayed")}</span>}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function ResultsSection({
  games,
  selectedId,
  onSelect,
}: {
  games: Game[];
  selectedId: number | null;
  onSelect: (gameId: number | null) => void;
}) {
  const { t } = useTranslation();
  if (games.length === 0) return null;
  return (
    <section className="lt-section" aria-label={t("ui:gameday.results")}>
      <h3 className="lt-section-title">{t("ui:gameday.results")}</h3>
      <ul className="lt-results" aria-label={t("ui:gameday.finishedAria")}>
        {games.map((game) => {
          const expanded = game.gameId === selectedId;
          const homeScore = game.home.score ?? 0;
          const awayScore = game.away.score ?? 0;
          const halves = halftimeLabel(game.home, game.away, game.status);
          return (
            <li key={game.gameId} className="lt-result">
              <button
                type="button"
                className="lt-result-row"
                aria-expanded={expanded}
                aria-controls={expanded ? `game-${game.gameId}` : undefined}
                onClick={() => onSelect(expanded ? null : game.gameId)}
              >
                <span className="lt-result-status">{statusLabel(game.status)}</span>
                <span
                  className={
                    homeScore > awayScore
                      ? "lt-result-team lt-result-home lt-winner"
                      : "lt-result-team lt-result-home"
                  }
                >
                  {teamName(game.home)}
                </span>
                <span className="lt-result-score">
                  {homeScore} : {awayScore}
                </span>
                <span
                  className={
                    awayScore > homeScore
                      ? "lt-result-team lt-result-away lt-winner"
                      : "lt-result-team lt-result-away"
                  }
                >
                  {teamName(game.away)}
                </span>
                {halves && <span className="lt-result-halves">{halves}</span>}
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** One gameday: compact header, selected game, then next and results. */
export function GamedaySection({
  group,
  now,
  selectedId,
  all,
  autoSelect = true,
  onSelect,
  onToggleAll,
  onEnsureAllTicks,
  highlighted,
}: GamedaySectionProps) {
  const liveGames = selectLiveGames(group.games);
  const upcoming = selectUpcomingGames(group.games);
  const finished = selectFinishedGames(group.games);
  const cancelled = group.gameday.notice?.kind === "cancel";
  const liveSelected =
    liveGames.find((game) => game.gameId === selectedId) ?? liveGames[0];
  const selectedFinished =
    finished.find((game) => game.gameId === selectedId) ?? null;
  const selectedGame =
    group.games.find((game) => game.gameId === selectedId) ?? null;
  const lead = liveGames.length === 0 ? upcoming[0] ?? null : null;
  const upcomingRows = lead ? upcoming.slice(1) : upcoming;
  const detailGame =
    selectedFinished ??
    (liveGames.length > 0
      ? liveSelected
      : autoSelect
        ? selectAutoGame(group.games)
        : null);
  const shareGame =
    selectedGame ?? detailGame ?? upcoming[0] ?? finished[0] ?? null;
  const headingId = `gameday-${group.gameday.id}`;
  const calendarHref = calendarUrl("gameday", group.gameday.id);
  // Direct children only know game ids; the gameday id comes from the group.
  const selectInGroup = (gameId: number | null) =>
    onSelect(group.gameday.id, gameId);

  return (
    <section className="lt-gameday" aria-labelledby={headingId}>
      <GamedayNoticeBanner notice={group.gameday.notice} />
      <TopBar
        league={group.league}
        gamedayName={group.gameday.name}
        liveCount={liveGames.length}
        shareGame={detailGame ? null : shareGame}
        calendarHref={calendarHref}
      />
      <div className="lt-layout">
        <div className="lt-primary">
          {liveGames.length > 0 && (
            <LiveStrip
              games={liveGames}
              selectedId={liveSelected.gameId}
              onSelect={selectInGroup}
              highlighted={highlighted}
            />
          )}
          {detailGame ? (
            <GameDetail
              game={detailGame}
              allExpanded={all && selectedId === detailGame.gameId}
              onToggleAll={() => onToggleAll(detailGame.gameId)}
              onEnsureAllTicks={() => onEnsureAllTicks(detailGame.gameId)}
              highlighted={highlighted}
            />
          ) : (
            <NoLive next={lead} now={now} cancelled={cancelled} />
          )}
        </div>
        <aside className="lt-rail">
          <GamedayCard
            group={group}
            liveCount={liveGames.length}
            calendarHref={calendarHref}
          />
          <NextSection games={upcomingRows} now={now} />
          <ResultsSection
            games={finished}
            selectedId={selectedId}
            onSelect={selectInGroup}
          />
        </aside>
      </div>
    </section>
  );
}
