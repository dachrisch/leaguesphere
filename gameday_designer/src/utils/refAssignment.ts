/**
 * Referee assignment for a generated tournament.
 *
 * Browser twin of `gameday_designer/service/officials_planner.py` (which backs
 * the "Schiedsrichter zuweisen" button); keep the rules in sync:
 *
 * - An official the template names for a game always wins (browser only: the
 *   button sees it as the game's existing official).
 * - A referee may neither play in nor referee a game that overlaps in time.
 * - A playoff slot is a reference ("winner of SF 1", "rank 2 of group A"). A
 *   team that could still end up in that slot is not a candidate. If no team is
 *   safe, a reference that is certainly somebody else is used instead ("loser
 *   of SF 1" for the final, "rank 3 of group A" for a semifinal), else the game
 *   stays open.
 * - An existing official is only replaced when it is missing or clashes.
 *
 * @module refAssignment
 */

import type { FlowEdge, GameNode, StageNode, GlobalTeam } from '../types/flowchart';
import { isGameToGameEdge, isStageToGameEdge } from '../types/flowchart';
import type { GameOutcomeSource, StageRankSource } from '../types/progressionMapping';
import type { TeamReference } from '../types/designer';
import { formatTeamReference } from './teamReference';
import { gamesOverlap, parseTime } from './timeCalculation';
import { DEFAULT_GAME_DURATION } from './tournamentConstants';

type GameReference = Extract<TeamReference, { type: 'winner' | 'loser' }>;
type StageReference = Extract<TeamReference, { type: 'rank' | 'groupRank' }>;

const isGameReference = (ref: TeamReference): ref is GameReference =>
  ref.type === 'winner' || ref.type === 'loser';
const isStageReference = (ref: TeamReference): ref is StageReference =>
  ref.type === 'rank' || ref.type === 'groupRank';

export function teamReferenceKey(ref: TeamReference): string {
  const stage = isStageReference(ref) ? ref.stageId : '';
  return `${ref.type}|${stage}|${formatTeamReference(ref)}`;
}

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

/** Whether every source game is over when `game` kicks off. */
function isDecided(sources: GameNode[], game: GameNode): boolean {
  const kickOff = game.data.startTime;
  return sources.length > 0 && !!kickOff && sources.every(({ data }) =>
    !!data.startTime &&
    parseTime(data.startTime) + (data.duration || DEFAULT_GAME_DURATION) <= parseTime(kickOff)
  );
}

class RefereePlanner {
  private readonly usage = new Map<string, number>();
  private readonly participants = new Map<string, TeamReference[]>();
  private readonly officials = new Map<string, TeamReference>();

  constructor(
    private readonly games: GameNode[],
    private readonly stages: StageNode[],
    private readonly teams: GlobalTeam[],
    private readonly edges: FlowEdge[]
  ) {
    games.forEach((game) => this.participants.set(game.id, this.resolveParticipants(game)));
  }

  plan(): GameNode[] {
    const toAssign: GameNode[] = [];
    for (const game of this.games) {
      const { official, standing } = game.data;
      const stage = this.stages.find((s) => s.id === game.parentId);
      const source = stage?.data.progressionMapping?.[standing]?.official;
      if (source) {
        const named = officialFromSource(source, this.stages);
        if (named) this.assign(game, named);
      } else if (official && this.isFree(official, game)) this.assign(game, official);
      else toAssign.push(game);
    }

    toAssign.sort((a, b) => (a.data.startTime ?? '').localeCompare(b.data.startTime ?? ''));
    for (const game of toAssign) {
      const chosen = this.choose(game);
      if (chosen) this.assign(game, chosen);
    }

    return this.games.map((game) => {
      const official = this.officials.get(game.id);
      // Games without a safe candidate keep whatever they had.
      return official ? { ...game, data: { ...game.data, official } } : game;
    });
  }

  private assign(game: GameNode, official: TeamReference): void {
    this.officials.set(game.id, official);
    this.usage.set(teamReferenceKey(official), this.used(official) + 1);
  }

  private used(ref: TeamReference): number {
    return this.usage.get(teamReferenceKey(ref)) ?? 0;
  }

  /** Who plays: progression edges win over stored references and team ids. */
  private resolveParticipants(game: GameNode): TeamReference[] {
    const slot = (
      handle: 'home' | 'away',
      dynamic: TeamReference | null,
      teamId: string | null
    ): TeamReference | null => {
      const edge = this.edges.find((e) => e.target === game.id && e.targetHandle === handle);
      return (
        (edge && this.edgeReference(edge)) ||
        dynamic ||
        (teamId ? { type: 'static', name: teamId } : null)
      );
    };
    const { homeTeamDynamic, homeTeamId, awayTeamDynamic, awayTeamId } = game.data;
    return [
      slot('home', homeTeamDynamic, homeTeamId),
      slot('away', awayTeamDynamic, awayTeamId),
    ].filter((ref): ref is TeamReference => ref !== null);
  }

  private edgeReference(edge: FlowEdge): TeamReference | null {
    if (isGameToGameEdge(edge)) {
      const source = this.games.find((g) => g.id === edge.source);
      return source ? { type: edge.sourceHandle, matchName: source.data.standing } : null;
    }
    const stage = this.stages.find((s) => s.id === edge.source);
    if (!stage || !isStageToGameEdge(edge)) return null;
    const { sourceRank: place, sourceGroup: groupName } = edge.data;
    const source = { place, stageId: stage.id, stageName: stage.data.name };
    return groupName ? { type: 'groupRank', groupName, ...source } : { type: 'rank', ...source };
  }

  private choose(game: GameNode): TeamReference | undefined {
    // Any team might still get an empty slot, so nobody is a safe referee.
    if (this.playing(game).length < 2) return undefined;

    // Least used first; among equals the idle team of the same group.
    const mates = new Set(
      this.games
        .filter((g) => g.parentId === game.parentId)
        .flatMap((g) => this.playing(g).map(teamReferenceKey))
    );
    const isOutsider = (ref: TeamReference) => (mates.has(teamReferenceKey(ref)) ? 0 : 1);
    const teams = this.teams
      .map((team): TeamReference => ({ type: 'static', name: team.id }))
      .sort((a, b) => this.used(a) - this.used(b) || isOutsider(a) - isOutsider(b));
    const references = this.referenceCandidates(game)
      .sort((a, b) => this.used(a) - this.used(b));

    return [...teams, ...references].find((ref) => this.isFree(ref, game));
  }

  private playing(game: GameNode): TeamReference[] {
    return this.participants.get(game.id)!;
  }

  private isFree(ref: TeamReference, game: GameNode): boolean {
    const blocked = [...this.playing(game)];
    for (const other of this.games) {
      if (other === game || !gamesOverlap(game.data, other.data)) continue;
      blocked.push(...this.playing(other));
      const official = this.officials.get(other.id);
      if (official) blocked.push(official);
    }
    return !blocked.some((other) => this.mayBeSame(ref, other));
  }

  /** Decided references, best first: lowest table places, losers, winners. */
  private referenceCandidates(game: GameNode): TeamReference[] {
    if (this.playing(game).every((ref) => ref.type === 'static')) return [];

    const ranks = new Map<string, StageReference>();
    for (const ref of this.games.flatMap((g) => this.playing(g)).filter(isStageReference)) {
      const sources = this.stageGames(ref);
      if (!isDecided(sources, game)) continue;
      const teams = this.sources(ref).filter((source) => source.type === 'static');
      for (let place = teams.length; place > 0; place--) {
        const candidate = { ...ref, place };
        ranks.set(teamReferenceKey(candidate), candidate);
      }
    }
    const finished = this.games.filter(
      (g) => this.gamesNamed(g.data.standing).length === 1 && isDecided([g], game)
    );
    const outcomes = (['loser', 'winner'] as const).flatMap((type) =>
      finished.map((g): TeamReference => ({ type, matchName: g.data.standing }))
    );
    return [...[...ranks.values()].sort((a, b) => b.place - a.place), ...outcomes];
  }

  private gamesNamed(standing: string): GameNode[] {
    return this.games.filter((g) => g.data.standing === standing);
  }

  private stageGames(ref: StageReference): GameNode[] {
    const inStage = this.games.filter((g) => g.parentId === ref.stageId);
    const inGroup = inStage.filter(
      (g) => ref.type === 'groupRank' && g.data.group === ref.groupName
    );
    return inGroup.length > 0 ? inGroup : inStage;
  }

  /** The slots whose teams `ref` may resolve to; empty when unknown. */
  private sources(ref: TeamReference): TeamReference[] {
    let games: GameNode[] = [];
    if (isGameReference(ref)) games = this.gamesNamed(ref.matchName);
    else if (isStageReference(ref)) games = this.stageGames(ref);
    const slots = games.flatMap((g) => this.playing(g));
    return [...new Map(slots.map((slot) => [teamReferenceKey(slot), slot])).values()];
  }

  /** Whether both slots could turn out to be one team (true if unsure). */
  private mayBeSame(a: TeamReference, b: TeamReference, seen: string[] = []): boolean {
    if (teamReferenceKey(a) === teamReferenceKey(b)) return true;
    if (a.type === 'static' && b.type === 'static') return false;
    if (this.areSiblings(a, b)) return false;

    // Follow brackets before tables, so ranks of one table still meet.
    const [ref, other] = isGameReference(b) || a.type === 'static' ? [b, a] : [a, b];
    const key = teamReferenceKey(ref);
    const sources = this.sources(ref);
    if (sources.length === 0 || seen.includes(key)) return true;
    return sources.some((source) => this.mayBeSame(source, other, [...seen, key]));
  }

  /** Different outcomes of the same game or table are different teams. */
  private areSiblings(a: TeamReference, b: TeamReference): boolean {
    if (isGameReference(a) && isGameReference(b)) {
      return a.matchName === b.matchName && this.gamesNamed(a.matchName).length === 1;
    }
    return (
      isStageReference(a) && isStageReference(b) && a.type === b.type && a.stageId === b.stageId
    );
  }
}

/**
 * Give every game that needs one a referee who is certainly free.
 *
 * @param games - All games, with their kick-off times and known participants
 * @param stages - All stages, with their resolved progression mapping
 * @param teams - The team pool to draw referees from
 * @param edges - Progression edges, when the games do not carry references yet
 * @returns The games; those without a safe candidate are returned unchanged
 */
export function assignRefereesToGames(
  games: GameNode[],
  stages: StageNode[],
  teams: GlobalTeam[],
  edges: FlowEdge[] = []
): GameNode[] {
  return new RefereePlanner(games, stages, teams, edges).plan();
}
