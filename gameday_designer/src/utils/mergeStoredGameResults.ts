/**
 * Merge stored Gameinfo results into a published designer canvas.
 *
 * The canvas is the designer's snapshot; the scorecard writes the stored
 * Gameresult rows on the server. When a published gameday is opened, the
 * stored results are laid over the nodes so scores, completion flags and
 * resolved playoff teams are shown without waiting for the designer result
 * endpoint to touch the canvas.
 */
import type { FlowState, GameNode, GameNodeData } from '../types/flowchart';
import { isGameNode } from '../types/flowchart';
import type { GameResultInput, GameResultsDisplay } from '../types/designer';

const COMPLETED_STATUSES = new Set(['beendet', 'completed']);
const IN_PROGRESS_STATUSES = new Set([
  'gestartet',
  '1. halbzeit',
  '2. halbzeit',
  'in_progress',
]);

/** Canvas status or null for a game that has not been played yet. */
export function storedGameStatus(
  status: string | undefined | null,
): 'COMPLETED' | 'IN_PROGRESS' | null {
  const value = (status ?? '').trim().toLowerCase();
  if (COMPLETED_STATUSES.has(value)) return 'COMPLETED';
  if (IN_PROGRESS_STATUSES.has(value)) return 'IN_PROGRESS';
  return null;
}

function storedTeamName(
  results: GameResultInput[],
  isHome: boolean,
): string | null {
  const row = results.find((result) => result.isHome === isHome);
  if (row === undefined) return null;
  return row.team_name ?? row.team?.name ?? null;
}

function scoresFromResults(results: GameResultInput[]) {
  const home = results.find((result) => result.isHome === true);
  const away = results.find((result) => result.isHome === false);
  if (home === undefined || away === undefined) return null;
  const homeFh = home.fh ?? 0;
  const awayFh = away.fh ?? 0;
  return {
    halftime: { home: homeFh, away: awayFh },
    final: {
      home: homeFh + (home.sh ?? 0),
      away: awayFh + (away.sh ?? 0),
    },
  };
}

function storedGameForNode(
  node: GameNode,
  byNodeId: Map<string, GameResultsDisplay>,
  games: GameResultsDisplay[],
): GameResultsDisplay | null {
  const linked = byNodeId.get(node.id);
  if (linked !== undefined) return linked;
  if (node.id.startsWith('swiss-')) {
    return (
      games.find(
        (game) =>
          game.stage === 'Swiss' && game.standing === node.data.standing,
      ) ?? null
    );
  }
  return (
    games.find(
      (game) =>
        (game.designer_node_id === undefined || game.designer_node_id === '') &&
        game.standing === node.data.standing,
    ) ?? null
  );
}

export function mergeStoredGameResults<T extends FlowState>(
  state: T,
  games: GameResultsDisplay[],
): T {
  if (games.length === 0 || !Array.isArray(state.nodes)) return state;
  const byNodeId = new Map<string, GameResultsDisplay>();
  for (const game of games) {
    if (game.designer_node_id) byNodeId.set(game.designer_node_id, game);
  }
  let changed = false;
  const nodes = state.nodes.map((node) => {
    if (!isGameNode(node)) return node;
    const game = storedGameForNode(node, byNodeId, games);
    if (game === null) return node;
    const status = storedGameStatus(game.status);
    if (status === null) return node;

    const fallback = scoresFromResults(game.results);
    const halftime = game.halftime_score ?? fallback?.halftime;
    const final = game.final_score ?? fallback?.final;
    const data: GameNodeData = { ...node.data, status };
    if (halftime !== undefined) data.halftime_score = halftime;
    if (final !== undefined) data.final_score = final;
    if (node.data.homeTeamDynamic) {
      const name = storedTeamName(game.results, true);
      if (name !== null) data.resolvedHomeTeam = name;
    }
    if (node.data.awayTeamDynamic) {
      const name = storedTeamName(game.results, false);
      if (name !== null) data.resolvedAwayTeam = name;
    }
    changed = true;
    return { ...node, data };
  });
  return changed ? { ...state, nodes } : state;
}
