/**
 * Smart Referee Assignment Utility
 *
 * Assigns referee teams to games using smart round-robin distribution.
 * Ensures each team refs the least number of times, and never refs when they're
 * playing or officiating at the same time.
 *
 * @module refAssignment
 */

import type { GameNode, StageNode, GlobalTeam } from '../types/flowchart';
import type { GameOutcomeSource, StageRankSource } from '../types/progressionMapping';
import type { TeamReference } from '../types/designer';
import { DEFAULT_GAME_DURATION } from './tournamentConstants';
import { parseTime } from './timeCalculation';

/** Turn a template's official source into a reference; the stage must be resolved already. */
function officialFromSource(
  source: GameOutcomeSource | StageRankSource,
  stages: StageNode[]
): TeamReference | null {
  if (source.type === 'rank') {
    const stage = stages.find((s) => s.id === source.sourceStageId);
    return stage
      ? { type: 'rank', place: source.sourceIndex + 1, stageId: stage.id, stageName: stage.data.name }
      : null;
  }
  return { type: source.type, matchName: source.sourceStanding };
}

/** True when both games have a start time and their playing times overlap. */
function gamesOverlap(a: GameNode, b: GameNode): boolean {
  if (!a.data.startTime || !b.data.startTime) return false;
  const startA = parseTime(a.data.startTime);
  const startB = parseTime(b.data.startTime);
  return (
    startA < startB + (b.data.duration ?? DEFAULT_GAME_DURATION) &&
    startB < startA + (a.data.duration ?? DEFAULT_GAME_DURATION)
  );
}

/**
 * Assign referees to games using smart round-robin algorithm
 *
 * Algorithm:
 * 1. A game whose template names an official (playoffs) gets that reference
 * 2. A game without two known teams gets no official: any real team might play in it
 * 3. Otherwise find all teams that neither play nor officiate in this game or in
 *    one at the same time, and pick the one with the least ref assignments so far
 *
 * @param games - All games in the tournament
 * @param stages - All stages, with their resolved progression mapping
 * @param teams - All available teams in the tournament
 * @returns Updated games with officials assigned
 */
export function assignRefereesToGames(
  games: GameNode[],
  stages: StageNode[],
  teams: GlobalTeam[]
): GameNode[] {
  // Track how many times each team has been assigned as a referee
  const refCount = new Map<string, number>(teams.map((team) => [team.id, 0]));
  const assignedRefs = new Map<string, string>();

  return games.map((game) => {
    const stage = stages.find((s) => s.id === game.parentId);
    const source = stage?.data.progressionMapping?.[game.data.standing]?.official;
    if (source) {
      return { ...game, data: { ...game.data, official: officialFromSource(source, stages) } };
    }
    if (!game.data.homeTeamId || !game.data.awayTeamId) return game;

    const busyTeamIds = new Set<string | null | undefined>();
    games
      .filter((other) => other.id === game.id || gamesOverlap(game, other))
      .forEach((other) => {
        busyTeamIds.add(other.data.homeTeamId);
        busyTeamIds.add(other.data.awayTeamId);
        busyTeamIds.add(assignedRefs.get(other.id));
      });

    const [refId] = teams
      .map((team) => team.id)
      .filter((teamId) => !busyTeamIds.has(teamId))
      .sort((a, b) => refCount.get(a)! - refCount.get(b)!);
    if (!refId) return game;

    refCount.set(refId, refCount.get(refId)! + 1);
    assignedRefs.set(game.id, refId);

    // We use the team ID as the name to ensure it matches the Select options in the UI
    // and can be resolved back to a real team during export/publish.
    return { ...game, data: { ...game.data, official: { type: 'static', name: refId } } };
  });
}
