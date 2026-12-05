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

interface TimedGame {
  id: string;
  start: number;
  end: number;
  standing: string;
}

/**
 * Collect the set of team IDs a game involves: the two playing teams plus the
 * official when it is a known global team ID.
 */
function collectParticipatingTeams(
  data: GameNodeData,
  teamMap: Map<string, GlobalTeam>
): Set<string> {
  const participatingTeams = new Set<string>();
  if (data.homeTeamId) participatingTeams.add(data.homeTeamId);
  if (data.awayTeamId) participatingTeams.add(data.awayTeamId);

  // Check official (if it's a team ID)
  if (data.official && typeof data.official === 'string' && teamMap.has(data.official)) {
    participatingTeams.add(data.official);
  }

  return participatingTeams;
}

/** Group every timed game under each team that participates in it. */
function groupGamesByTeam(
  gameNodes: FlowNode[],
  teamMap: Map<string, GlobalTeam>
): Map<string, TimedGame[]> {
  const gamesByTeam = new Map<string, TimedGame[]>();

  for (const node of gameNodes) {
    const data = node.data as GameNodeData;
    const startTimeStr = data.startTime;

    // Skip games without start time
    if (!startTimeStr) continue;

    try {
      const startMinutes = parseTime(startTimeStr);
      const duration = data.duration || DEFAULT_GAME_DURATION;

      const gameInfo: TimedGame = {
        id: node.id,
        start: startMinutes,
        end: startMinutes + duration,
        standing: data.standing || node.id,
      };

      collectParticipatingTeams(data, teamMap).forEach((teamId) => {
        if (!gamesByTeam.has(teamId)) {
          gamesByTeam.set(teamId, []);
        }
        gamesByTeam.get(teamId)!.push(gameInfo);
      });
    } catch {
      continue;
    }
  }

  return gamesByTeam;
}

/** Emit a team_overlap error for every pair of overlapping games per team. */
function findTeamOverlaps(
  gamesByTeam: Map<string, TimedGame[]>,
  teamMap: Map<string, GlobalTeam>
): FlowValidationError[] {
  const errors: FlowValidationError[] = [];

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
            game2: next.standing,
          },
          affectedNodes: [current.id, next.id],
        });
      }
    }
  }

  return errors;
}

/**
 * Check for team capacity conflicts (Phase 3).
 * Detects if a team is scheduled to play multiple games at the same time.
 */
export function checkTeamCapacity(
  nodes: FlowNode[],
  globalTeams: GlobalTeam[]
): FlowValidationError[] {
  const gameNodes = nodes.filter(isGameNode);
  const teamMap = new Map(globalTeams.map((t) => [t.id, t]));
  const gamesByTeam = groupGamesByTeam(gameNodes, teamMap);
  return findTeamOverlaps(gamesByTeam, teamMap);
}