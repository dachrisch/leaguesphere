/**
 * Pure helpers for GameTable (extracted so the component file stays within the
 * source-size budget). Behavior is identical to the previous inline functions.
 */

import type { GameNode, FlowNode, FlowEdge, GameNodeData } from '../../../types/flowchart';
import { isGameNode } from '../../../types/flowchart';
import { isRankReference } from '../../../types/designer';
import {
  findSourceGameForReference,
  findSourceStageForReference,
  getGamePath,
} from '../../../utils/edgeAnalysis';

/** Group eligible source games by their stage path (shared by team + official cells). */
export function groupGamesByStage(
  eligibleGames: GameNode[],
  allNodes: FlowNode[]
): Map<string, { name: string; games: GameNode[] }> {
  const gamesByStage = new Map<string, { name: string; games: GameNode[] }>();
  eligibleGames.forEach((sourceGame) => {
    const sourcePath = getGamePath(sourceGame.id, allNodes);
    const stageId = sourcePath?.stage.id || '';
    if (!gamesByStage.has(stageId)) {
      gamesByStage.set(stageId, { name: sourcePath?.stage.data.name || '', games: [] });
    }
    gamesByStage.get(stageId)!.games.push(sourceGame);
  });
  return gamesByStage;
}

/** Resolve the current react-select value for an official (static / dynamic / rank). */
export function resolveOfficialValue(official: GameNodeData['official'], allNodes: FlowNode[]): string {
  if (typeof official === 'string') {
    return official;
  }
  if (official) {
    if (official.type === 'static') {
      return official.name;
    }
    if (official.type === 'winner' || official.type === 'loser') {
      // Officials aren't wired into game-to-game edges like home/away teams,
      // so resolve the source game by matching `standing`.
      const sourceGame = allNodes.find(
        (n) => isGameNode(n) && n.data.standing === official.matchName
      ) as GameNode | undefined;
      if (sourceGame) {
        return `${official.type}:${sourceGame.id}`;
      }
    } else if (official.type === 'rank') {
      return `rank:${official.stageId}:${official.place}`;
    } else if (official.type === 'groupRank') {
      return `rank:group:${official.stageId}:${official.groupName}:${official.place}`;
    }
  }
  return '';
}

/** Resolve the current react-select value for a home/away team cell. */
export function resolveTeamCurrentValue(
  game: GameNode,
  slot: 'home' | 'away',
  dynamicRef: GameNodeData['homeTeamDynamic'],
  teamId: string | null | undefined,
  edges: FlowEdge[],
  allNodes: FlowNode[]
): string {
  if (dynamicRef) {
    if (isRankReference(dynamicRef)) {
      const source = findSourceStageForReference(game.id, slot, edges, allNodes);
      if (source) return `rank:${source.stage.id}:${source.rank}`;
    } else {
      const sourceGame = findSourceGameForReference(game.id, slot, edges, allNodes);
      if (sourceGame) return `${dynamicRef.type === 'loser' ? 'loser' : 'winner'}:${sourceGame.id}`;
    }
  } else if (teamId) {
    return teamId;
  }
  return '';
}

/** Whether the given slot holds the winning team (final score present + higher). */
export function computeIsWinner(data: GameNodeData, slot: 'home' | 'away'): boolean {
  return !!(
    data.final_score &&
    ((slot === 'home' && data.final_score.home > data.final_score.away) ||
      (slot === 'away' && data.final_score.away > data.final_score.home))
  );
}

/** The display score string for a game row. */
export function formatGameScore(game: GameNode): string {
  if (game.data.final_score) {
    return `${game.data.final_score.home}:${game.data.final_score.away}`;
  }
  if (game.data.halftime_score) {
    return `(${game.data.halftime_score.home}:${game.data.halftime_score.away})`;
  }
  return '--:--';
}

/** Compose the row className from the highlight flags. */
export function computeRowClassName(isHighlighted: boolean, isSourceHighlighted: boolean, isUpstream: boolean): string {
  return `${isHighlighted ? 'element-highlighted' : ''} ${isSourceHighlighted ? 'source-highlighted' : ''} ${isUpstream ? 'element-highlighted' : ''}`;
}