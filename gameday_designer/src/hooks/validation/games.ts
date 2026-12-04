/**
 * Validation rule family: games.
 *
 * Moved verbatim from useFlowValidation.ts (N4).
 */

import type {
  FlowNode,
  FlowValidationWarning,
  GameNodeData,
  GlobalTeam,
  GlobalTeamGroup,
} from '../../types/flowchart';
import {
  isGameNode,
} from '../../types/flowchart';

/**
 * Check for uneven game distribution (Phase 3).
 * Warns if teams in a group have significantly different game counts.
 */
export function checkUnevenGames(
  nodes: FlowNode[],
  globalTeams: GlobalTeam[],
  globalTeamGroups: GlobalTeamGroup[]
): FlowValidationWarning[] {
  const warnings: FlowValidationWarning[] = [];
  const gameNodes = nodes.filter(isGameNode);

  // Group teams by their group ID
  const teamsByGroup = new Map<string, string[]>();
  for (const team of globalTeams) {
    if (team.groupId) {
      const groupTeams = teamsByGroup.get(team.groupId) || [];
      groupTeams.push(team.id);
      teamsByGroup.set(team.groupId, groupTeams);
    }
  }

  // Count games for each team
  const gameCounts = new Map<string, number>();
  for (const node of gameNodes) {
    const data = node.data as GameNodeData;
    if (data.homeTeamId) {
      gameCounts.set(data.homeTeamId, (gameCounts.get(data.homeTeamId) || 0) + 1);
    }
    if (data.awayTeamId) {
      gameCounts.set(data.awayTeamId, (gameCounts.get(data.awayTeamId) || 0) + 1);
    }
  }

  // Check each group for uneven distribution
  for (const [groupId, teamIds] of teamsByGroup) {
    if (teamIds.length < 2) continue;

    const counts = teamIds.map(id => gameCounts.get(id) || 0);
    const minGames = Math.min(...counts);
    const maxGames = Math.max(...counts);

    // If there's any difference in game counts within a group, warn
    if (minGames !== maxGames) {
      const groupName = globalTeamGroups.find(g => g.id === groupId)?.name || 'Unknown Group';
      
      warnings.push({
        id: `uneven_distribution_${groupId}`,
        type: 'uneven_game_distribution',
        message: `Group "${groupName}" has uneven game distribution (min: ${minGames}, max: ${maxGames})`,
        messageKey: 'uneven_game_distribution',
        messageParams: {
          group: groupName,
          minGames,
          maxGames
        },
        affectedNodes: [groupId], // Use groupId as target
      });
    }
  }

  return warnings;
}

/**
 * Check if there are no games in the schedule.
 */
export function checkNoGames(nodes: FlowNode[]): FlowValidationWarning[] {
  const gameNodes = nodes.filter(isGameNode);
  if (gameNodes.length === 0) {
    return [
      {
        id: 'no_games_in_schedule',
        type: 'no_games',
        message: 'No games have been added to the schedule',
        messageKey: 'no_games',
        messageParams: {},
        affectedNodes: ['fields-card'],
      },
    ];
  }
  return [];
}
