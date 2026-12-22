import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import type { Game } from "../api/types";
import { t as translate } from "../i18n/translate";
import Screen from "../components/Screen";
import SnapshotHint from "../components/SnapshotHint";
import TeamLogo from "../components/TeamLogo";
import RefusedWrites from "../components/RefusedWrites";
import { gameTag, type GameTag } from "../components/tag";
import type { SyncStatus } from "../session/useSyncStatus";
import {
  daySummary,
  formatGameTime,
  groupGamesByFieldAndTime,
} from "./gameTimetable";

export { formatGameTime } from "./gameTimetable";

interface GameListProps {
  games: Game[];
  onSelect: (game: Game) => void;
  onResume: (game: Game) => void;
  /** Gameday name; Task 21 passes it, the default keeps the screen usable alone. */
  title?: string;
  /** Gameday date and venue, shown under the title. */
  subtitle?: string;
  /** The gameday's league, shown beside the refused entries (R64). */
  leagueLabel?: string | null;
  /**
   * The queue state, for the refused entries: an op the server rejected after
   * a role change is shown here with its game, so it is visible without
   * opening the finalise screen.
   */
  refused?: SyncStatus;
  /** True while the whole gameday is shown, not only the user's crew. */
  allGames?: boolean;
  /** Switches between "my games" and the whole gameday (`?team=*`). */
  onToggleAll?: () => void;
  /**
   * The official's own list was empty, so the flow shows the whole gameday
   * instead of a dead end; the screen says why.
   */
  fallback?: boolean;
  /** Age of a stored games list; `null` when it came from the server. */
  staleSince?: number | null;
  /** Header chrome owned by the flow. */
  onBack?: () => void;
  onLogout?: () => void;
}

function isScore(value: number | null | undefined): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

/** `7:21`, or `–` while either side of the result is missing. */
export function formatGameScore(
  home: number | null | undefined,
  away: number | null | undefined,
): string {
  if (!isScore(home) || !isScore(away)) {
    return "–";
  }
  return `${home}:${away}`;
}

/** Bracket placeholders arrive as `null`; an empty name is just as useless. */
function teamLabel(name: string | null, display?: string | null): string {
  const value = display?.trim() || name;
  return value !== null && value.trim() !== "" ? value : "–";
}

/**
 * The game the official most likely opens next: a running one first (it is
 * being tracked), otherwise the earliest open one. The list arrives in
 * schedule order.
 */
export function nextGame(games: Game[]): Game | null {
  const running = games.find((game) => gameTag(game.status).action === "resume");
  if (running !== undefined) {
    return running;
  }
  return games.find((game) => gameTag(game.status).action === "select") ?? null;
}

function NextGame({
  game,
  onSelect,
  onResume,
  wide = false,
}: {
  game: Game;
  onSelect: (game: Game) => void;
  onResume: (game: Game) => void;
  wide?: boolean;
}) {
  const { t } = useTranslation();
  const resume = gameTag(game.status).action === "resume";
  return (
    <section aria-label={t("ui:gameList.next")} className="nextgame">
      <p className="nextgame-k">
        {resume
          ? wide
            ? t("ui:gameList.runningWide")
            : t("ui:gameList.running")
          : t("ui:gameList.next")}
      </p>
      <p className="nextgame-when">
        {t("ui:gameList.when", {
          time: formatGameTime(game.scheduled),
          field: game.field,
        })}
        {game.passcheck === false
          ? ` · ${t("ui:gameList.noPasscheck")}`
          : ""}
      </p>
      <p className="nextgame-team nextgame-home">
        <TeamLogo name={game.home} />
        <span className="nextgame-name">{teamLabel(game.home, game.home_display)}</span>
        {wide ? (
          <span className="nextgame-score">
            {isScore(game.points_home) ? game.points_home : "–"}
          </span>
        ) : null}
      </p>
      <p className="nextgame-team nextgame-away">
        <TeamLogo name={game.away} />
        <span className="nextgame-name">{teamLabel(game.away, game.away_display)}</span>
        {wide ? (
          <span className="nextgame-score">
            {isScore(game.points_away) ? game.points_away : "–"}
          </span>
        ) : null}
      </p>
      <button
        className="nextgame-go"
        onClick={() => (resume ? onResume(game) : onSelect(game))}
        type="button"
      >
        {resume ? t("ui:gameList.resume") : t("ui:gameList.prepare")}
      </button>
    </section>
  );
}

function rowName(game: Game, tag: GameTag): string {
  const parts = [
    formatGameTime(game.scheduled),
    translate("ui:setup.field", { field: game.field }),
    translate("ui:gameList.match", {
      home: teamLabel(game.home, game.home_display),
      away: teamLabel(game.away, game.away_display),
    }),
    formatGameScore(game.points_home, game.points_away),
    tag.label,
  ];
  // The chip is visual only; without this the passcheck state is invisible to
  // screen readers.
  if (game.passcheck === true) {
    parts.push(translate("ui:gameList.passcheckChecked"));
  } else if (game.passcheck === false) {
    parts.push(translate("ui:gameList.noPasscheck"));
  }
  return parts.join(", ");
}

function RowBody({ game, tag }: { game: Game; tag: GameTag }) {
  const { t } = useTranslation();
  const officials = game.officials.trim();
  const passcheck = game.passcheck;
  const hasChip = passcheck === true || passcheck === false;

  return (
    <>
      <span>
        <span className="game-time">{formatGameTime(game.scheduled)}</span>
        <span className="game-field">
          {t("ui:setup.field", { field: game.field })}
        </span>
      </span>
      <span className="game-main">
        <span className="game-pair">
          <TeamLogo name={game.home} />
          <span className="game-pair-names">
            {teamLabel(game.home, game.home_display)} – {teamLabel(game.away, game.away_display)}
          </span>
          <TeamLogo name={game.away} />
        </span>
        {officials !== "" || hasChip ? (
          <span className="game-sub">
            {officials === "" ? null : (
              // Only this part shortens: the passcheck status beside it must
              // survive a narrow row.
              <span className="game-officials">
                {officials}
                {hasChip ? " · " : null}
              </span>
            )}
            {passcheck === true ? (
              <span className="chip-ok">
                {t("ui:gameList.passcheckChip")}
              </span>
            ) : null}
            {passcheck === false ? (
              <span className="chip-miss">
                {t("ui:gameList.noPasscheck")}
              </span>
            ) : null}
          </span>
        ) : null}
      </span>
      <span className="game-right">
        <span className="game-score">
          {formatGameScore(game.points_home, game.points_away)}
        </span>
        <span className={`tag tag-${tag.variant}`}>{tag.label}</span>
      </span>
    </>
  );
}

function TimetableCard({
  game,
  onSelect,
  onResume,
}: {
  game: Game;
  onSelect: (game: Game) => void;
  onResume: (game: Game) => void;
}) {
  const { t } = useTranslation();
  const tag = gameTag(game.status);
  const officials = game.officials.trim();
  const className =
    tag.action === "resume" ? "timetable-card running" : "timetable-card";
  const body = (
    <>
      <span className="timetable-card-top">
        <span className={`tag tag-${tag.variant}`}>{tag.label}</span>
        {game.passcheck === true ? (
          <span className="chip-ok">{t("ui:gameList.passcheckChip")}</span>
        ) : game.passcheck === false ? (
          <span className="chip-miss">{t("ui:gameList.noPasscheck")}</span>
        ) : null}
      </span>
      <span className="timetable-teams">
        {(
          [
            [game.home, game.points_home, game.home_display],
            [game.away, game.points_away, game.away_display],
          ] as const
        ).map(([name, points, display], index) => (
          <span className="timetable-team" key={index === 0 ? "home" : "away"}>
            <TeamLogo name={name} />
            <span className="timetable-name">{teamLabel(name, display)}</span>
            <span className="timetable-score">
              {isScore(points) ? points : "–"}
            </span>
          </span>
        ))}
      </span>
      <span className="timetable-officials">
        {officials === "" ? t("ui:gameList.noScorecard") : officials}
      </span>
    </>
  );

  if (tag.action === "none") {
    return <div className={className}>{body}</div>;
  }
  return (
    <button
      aria-label={rowName(game, tag)}
      className={className}
      onClick={() => (tag.action === "resume" ? onResume(game) : onSelect(game))}
      type="button"
    >
      {body}
    </button>
  );
}

function Timetable({
  games,
  onSelect,
  onResume,
}: {
  games: Game[];
  onSelect: (game: Game) => void;
  onResume: (game: Game) => void;
}) {
  const { t } = useTranslation();
  const { fields, rows } = groupGamesByFieldAndTime(games);
  return (
    <section
      aria-label={t("ui:gameList.timetableGroup")}
      className="timetable"
      style={{
        gridTemplateColumns: `88px repeat(${fields.length}, minmax(220px, 1fr))`,
      }}
      tabIndex={0}
    >
      <div className="timetable-head">
        <span className="timetable-corner">{t("ui:gameList.kickoff")}</span>
        {fields.map((field) => (
          <h2 key={field}>{t("ui:setup.field", { field })}</h2>
        ))}
      </div>
      {rows.map((row) => (
        <div className="timetable-row" key={row.time}>
          <time className="timetable-time" dateTime={row.time === "–" ? undefined : row.time}>
            {row.time}
          </time>
          {row.cells.map((cell, index) =>
            cell.length === 0 ? (
              <div aria-hidden="true" className="timetable-empty" key={fields[index]} />
            ) : (
              <div className="timetable-cell" key={fields[index]}>
                {cell.map((game) => (
                  <TimetableCard
                    game={game}
                    key={game.id}
                    onResume={onResume}
                    onSelect={onSelect}
                  />
                ))}
              </div>
            ),
          )}
        </div>
      ))}
    </section>
  );
}

/**
 * From this width the list becomes sidebar + field plan. It must match the
 * wide game list media query in app.css: below it a two-field plan has no room
 * beside the 380px sidebar.
 */
export const WIDE_LIST_QUERY = "(min-width: 1040px)";

/** CSS owns the appearance; this query only chooses which markup is present. */
function useWideLayout(): boolean {
  const [wide, setWide] = useState(
    () =>
      typeof window.matchMedia === "function" &&
      window.matchMedia(WIDE_LIST_QUERY).matches,
  );
  useEffect(() => {
    if (typeof window.matchMedia !== "function") {
      return;
    }
    const query = window.matchMedia(WIDE_LIST_QUERY);
    const onChange = () => setWide(query.matches);
    query.addEventListener("change", onChange);
    return () => query.removeEventListener("change", onChange);
  }, []);
  return wide;
}

export default function GameList({
  games,
  onSelect,
  onResume,
  title,
  subtitle,
  leagueLabel = null,
  refused,
  allGames = false,
  onToggleAll,
  fallback = false,
  staleSince = null,
  onBack,
  onLogout,
}: GameListProps) {
  const { t } = useTranslation();
  const actionable = games.filter(
    (game) => gameTag(game.status).action !== "none",
  );
  // One game needs no shortcut to itself.
  const next = actionable.length > 1 ? nextGame(games) : null;
  const count = (mine: boolean): string => {
    if (mine && fallback) {
      return t("ui:gameList.countZero");
    }
    return mine === !allGames
      ? t("ui:gameList.count", { count: games.length })
      : "";
  };
  const wide = useWideLayout();
  const summary = daySummary(games);
  const multipleFields = new Set(games.map((game) => game.field)).size > 1;

  return (
    <Screen
      className="app-shell-games"
      onBack={onBack}
      onLogout={onLogout}
      sub={subtitle}
      title={title ?? t("ui:gameList.title")}
    >
      <SnapshotHint updatedAt={staleSince} />
      {refused === undefined ? null : (
        <RefusedWrites
          games={games}
          league={leagueLabel}
          status={refused}
        />
      )}
      {onToggleAll === undefined ? null : (
        <>
          <div
            aria-label={t("ui:gameList.scopeGroup")}
            className="scopeseg"
            role="group"
          >
            {([true, false] as const).map((mine) => {
              const pressed = mine ? !allGames : allGames;
              return (
                <button
                  aria-pressed={pressed}
                  className={pressed ? "scopeopt sel" : "scopeopt"}
                  disabled={mine && fallback}
                  key={mine ? "mine" : "all"}
                  onClick={pressed ? undefined : onToggleAll}
                  type="button"
                >
                  {mine ? t("ui:gameList.mine") : t("ui:gameList.all")}
                  {count(mine)}
                </button>
              );
            })}
          </div>
          {fallback ? (
            <p className="scopenote">
              {t("ui:gameList.fallbackNote")}
            </p>
          ) : null}
        </>
      )}
      {games.length === 0 ? (
        <div className="empty-state" role="status">
          <h2 className="empty-title">{t("ui:gameList.emptyTitle")}</h2>
          <p className="empty-text">
            {t("ui:gameList.emptyText")}
          </p>
        </div>
      ) : (
        <>
          {next === null ? null : (
            <NextGame game={next} onResume={onResume} onSelect={onSelect} wide={wide} />
          )}
          {wide ? (
            <section
              aria-label={t("ui:gameList.daySummary")}
              className="sumline day-summary"
            >
              <div><b>{summary.running}</b>{t("ui:tag.live")}</div>
              <div><b>{summary.open}</b>{t("ui:tag.open")}</div>
              <div><b>{summary.finished}</b>{t("ui:tag.done")}</div>
            </section>
          ) : null}
          {wide && multipleFields ? (
            <Timetable games={games} onResume={onResume} onSelect={onSelect} />
          ) : (
          <ul className="game-list">
            {games.map((game) => {
              const tag = gameTag(game.status);
              const handleClick =
                tag.action === "none"
                  ? undefined
                  : () =>
                      tag.action === "resume"
                        ? onResume(game)
                        : onSelect(game);
              return (
                <li key={game.id}>
                  {handleClick === undefined ? (
                    <div className="game-row">
                      <RowBody game={game} tag={tag} />
                    </div>
                  ) : (
                    <button
                      aria-label={rowName(game, tag)}
                      className="game-row"
                      onClick={handleClick}
                      type="button"
                    >
                      <RowBody game={game} tag={tag} />
                    </button>
                  )}
                </li>
              );
            })}
          </ul>
          )}
          <p className="vnote">
            {t("ui:gameList.note")}
          </p>
        </>
      )}
    </Screen>
  );
}
