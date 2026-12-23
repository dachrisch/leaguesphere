import type { Game } from "../types";
import { teamDisplayName } from "../format";
import { FollowTeamButton } from "./FollowTeamButton";
import { GameTabs } from "./GameTabs";
import { ResultCardButton } from "./ResultCardButton";
import { Scoreboard } from "./Scoreboard";

interface GameDetailProps {
  game: Game;
  allExpanded: boolean;
  onToggleAll: () => void;
  onEnsureAllTicks: () => void;
  highlighted?: ReadonlySet<string>;
}

/** The expanded game: scoreboard and event history. */
export function GameDetail({
  game,
  allExpanded,
  onToggleAll,
  onEnsureAllTicks,
  highlighted,
}: GameDetailProps) {
  const headingId = `game-heading-${game.gameId}`;
  const home = teamDisplayName(game.home);
  const away = teamDisplayName(game.away);

  return (
    <section
      id={`game-${game.gameId}`}
      className="lt-game-detail"
      aria-labelledby={headingId}
    >
      <h2 id={headingId} className="lt-sr" tabIndex={-1}>
        {home} – {away}
      </h2>
      <Scoreboard game={game} />
      <ResultCardButton gameId={game.gameId} />
      <FollowTeamButton
        teams={[
          { id: game.home.id, name: teamDisplayName(game.home) },
          { id: game.away.id, name: teamDisplayName(game.away) },
        ]}
      />
      <GameTabs
        game={game}
        allExpanded={allExpanded}
        onToggleAll={onToggleAll}
        onEnsureAllTicks={onEnsureAllTicks}
        highlighted={highlighted}
      />
    </section>
  );
}
