/**
 * Validation rule family: capacity.
 *
 * Moved verbatim from useFlowValidation.ts (N4).
 */

import type {
  FlowNode,
  FlowValidationError,
  GameNodeData,
  GlobalTeam,
} from '../../types/flowchart';
import {
  isGameNode,
} from '../../types/flowchart';
import { DEFAULT_GAME_DURATION } from '../../utils/tournamentConstants';
import { parseTime } from '../../utils/timeCalculation';

/**
 * Check for team capacity conflicts (Phase 3).
 * Detects if a team is scheduled to play multiple games at the same time.
 */
export function checkTeamCapacity(
  nodes: FlowNode[],
  globalTeams: GlobalTeam[]
): FlowValidationError[] {
  const errors: FlowValidationError[] = [];
  const gameNodes = nodes.filter(isGameNode);
  const teamMap = new Map(globalTeams.map(t => [t.id, t]));

  // Group games by team ID
  const gamesByTeam = new Map<string, { id: string; start: number; end: number; standing: string }[]>();

  for (const node of gameNodes) {
    const data = node.data as GameNodeData;
    const startTimeStr = data.startTime;
    
    // Skip games without start time
    if (!startTimeStr) continue;

    try {
      const startMinutes = parseTime(startTimeStr);
      const duration = data.duration || DEFAULT_GAME_DURATION;
      const endMinutes = startMinutes + duration;

      const gameInfo = {
        id: node.id,
        start: startMinutes,
        end: endMinutes,
        standing: data.standing || node.id
      };

      const participatingTeams = new Set<string>();
      if (data.homeTeamId) participatingTeams.add(data.homeTeamId);
      if (data.awayTeamId) participatingTeams.add(data.awayTeamId);
      
      // Check official (if it's a team ID)
      if (data.official && typeof data.official === 'string') {
        // Simple check: is it in our global teams list?
        if (teamMap.has(data.official)) {
          participatingTeams.add(data.official);
        }
      }

      participatingTeams.forEach(teamId => {
        if (!gamesByTeam.has(teamId)) {
          gamesByTeam.set(teamId, []);
        }
        gamesByTeam.get(teamId)!.push(gameInfo);
      });

    } catch {
      continue;
    }
  }

  // Check for overlaps for each team
  for (const [teamId, games] of gamesByTeam) {
    // Need at least 2 games to have an overlap
    if (games.length < 2) continue;

    // Sort by start time
    games.sort((a, b) => a.start - b.start);

    for (let i = 0; i < games.length - 1; i++) {
      const current = games[i];
      const next = games[i + 1];

      // Check overlap: if next game starts before current game ends
      if (next.start < current.end) {
        const teamName = teamMap.get(teamId)?.label || 'Unknown Team';
        
        errors.push({
          id: `capacity_${teamId}_${current.id}_${next.id}`,
          type: 'team_overlap',
          message: `Team "${teamName}" is scheduled in overlapping games: "${current.standing}" and "${next.standing}"`,
          messageKey: 'team_overlap',
          messageParams: {
            team: teamName,
            game1: current.standing,
            game2: next.standing
          },
          affectedNodes: [current.id, next.id],
        });
      }
    }
  }

  return errors;
}
