import { describe, it, expect } from 'vitest';
import { assignRefereesToGames } from '../refAssignment';
import { assignTeamsToTournamentGames } from '../teamAssignment';
import { generateTournament } from '../tournamentGenerator';
import { getAllTemplates } from '../tournamentTemplates';
import { gamesOverlap } from '../timeCalculation';
import {
  createGameNode,
  createGameToGameEdge,
  createStageNode,
  createStageToGameEdge,
} from '../../types/flowchart';
import type { FlowEdge, GameNode, GameNodeData, GlobalTeam } from '../../types/flowchart';
import type { TeamReference } from '../../types/designer';

const pool = (...ids: string[]): GlobalTeam[] =>
  ids.map((id, order) => ({ id, label: id.toUpperCase(), groupId: null, order }));

type Slot = string | TeamReference | null;

function game(
  id: string,
  home: Slot,
  away: Slot,
  startTime: string | undefined,
  options: { stage?: string; official?: TeamReference; standing?: string; group?: string; duration?: number } = {}
): GameNode {
  const node = createGameNode(id, { x: 0, y: 0 });
  const slot = (prefix: 'home' | 'away', value: Slot) =>
    typeof value === 'string' || value === null
      ? { [`${prefix}TeamId`]: value }
      : { [`${prefix}TeamDynamic`]: value };
  return {
    ...node,
    parentId: options.stage ?? 'stage',
    data: {
      ...node.data,
      standing: options.standing ?? id,
      startTime,
      duration: options.duration ?? 60,
      official: options.official ?? null,
      group: options.group,
      ...slot('home', home),
      ...slot('away', away),
    } as GameNodeData,
  };
}

const team = (name: string): TeamReference => ({ type: 'static', name });
const winner = (matchName: string): TeamReference => ({ type: 'winner', matchName });
const loser = (matchName: string): TeamReference => ({ type: 'loser', matchName });
const rank = (place: number, stageId: string): TeamReference =>
  ({ type: 'rank', place, stageId, stageName: stageId });
const groupRank = (place: number, groupName: string): TeamReference =>
  ({ type: 'groupRank', place, groupName, stageId: 'groups', stageName: 'groups' });

/** Three teams of one group, one game per hour from 10:00. */
const roundRobin = (g: string, options = {}) =>
  [[1, 2], [2, 3], [3, 1]].map(([home, away], i) =>
    game(`${g}${i}`, `${g}-${home}`, `${g}-${away}`, `${10 + i}:00`, { stage: `stage-${g}`, ...options })
  );

const SIX = pool('a-1', 'a-2', 'a-3', 'b-1', 'b-2', 'b-3');

function officialsOf(games: GameNode[]): Record<string, TeamReference | null> {
  return Object.fromEntries(games.map((g) => [g.id, g.data.official]));
}

function assign(games: GameNode[], teams = SIX, edges: FlowEdge[] = []) {
  return officialsOf(assignRefereesToGames(games, [], teams, edges));
}

const IDLE = {
  a0: team('a-3'), a1: team('a-1'), a2: team('a-2'),
  b0: team('b-3'), b1: team('b-1'), b2: team('b-2'),
};

describe('assignRefereesToGames', () => {
  it('lets the idle team of the group referee on two parallel fields', () => {
    expect(assign([...roundRobin('a'), ...roundRobin('b')])).toEqual(IDLE);
  });

  it('never double-books and stays balanced on one field', () => {
    const slots: Record<string, string> = { a0: '10:00', b0: '11:00', a1: '12:00', b1: '13:00', a2: '14:00', b2: '15:00' };
    const games = [...roundRobin('a'), ...roundRobin('b')].map((g) => ({
      ...g,
      data: { ...g.data, startTime: slots[g.id] },
    }));
    const result = assignRefereesToGames(games, [], SIX);
    const refs = result.map((g) => (g.data.official as { name: string }).name);
    result.forEach((g, i) => expect([g.data.homeTeamId, g.data.awayTeamId]).not.toContain(refs[i]));
    expect(new Set(refs).size).toBe(6);
  });

  it('keeps valid officials and replaces only missing or clashing ones', () => {
    const [a0, a1, a2] = roundRobin('a');
    const [b0, b1, b2] = roundRobin('b');
    a0.data.official = team('b-3'); // free, though not of the group
    b0.data.official = team('a-3');
    a1.data.official = team('b-2'); // plays on the other field
    const result = assign([a0, a1, a2, b0, b1, b2]);
    expect(result).toMatchObject({ a0: team('b-3'), b0: team('a-3'), a1: team('a-1') });
  });

  it('leaves a game alone when every team is busy', () => {
    const games = [
      game('g1', 'a', 'b', '10:00', { official: team('c') }),
      game('g2', 'c', 'd', '10:30'),
    ];
    expect(assign(games, pool('a', 'b', 'c', 'd'))).toEqual({ g1: team('c'), g2: null });
  });

  it('uses references in playoffs, never a team that could still qualify', () => {
    const games = [
      ...roundRobin('a'),
      ...roundRobin('b'),
      game('HF1', rank(1, 'stage-a'), rank(2, 'stage-b'), '14:00'),
      game('HF2', rank(1, 'stage-b'), rank(2, 'stage-a'), '14:00'),
      game('P3', loser('HF1'), loser('HF2'), '15:00'),
      game('P1', winner('HF1'), winner('HF2'), '16:00'),
    ];
    const result = assign(games);
    expect([result.HF1, result.HF2]).toEqual(
      expect.arrayContaining([rank(3, 'stage-a'), rank(3, 'stage-b')])
    );
    expect(result.P3?.type).toBe('winner');
    expect(result.P1?.type).toBe('loser');
  });

  it('tells the groups of one stage apart', () => {
    const games = [
      ...roundRobin('a', { stage: 'groups', group: 'A' }),
      ...roundRobin('b', { stage: 'groups', group: 'B' }),
      game('HF1', groupRank(1, 'A'), groupRank(2, 'B'), '14:00'),
    ];
    expect(assign(games).HF1).toEqual(groupRank(3, 'A'));
  });

  it('prefers a team that cannot reach the game over a reference', () => {
    const games = [game('HF1', 'a', 'b', '10:00'), game('P1', winner('HF1'), 'c', '12:00')];
    expect(assign(games, pool('a', 'b', 'c', 'd')).P1).toEqual(team('d'));
  });

  it('leaves a playoff game open without an unambiguous reference', () => {
    const teams = pool('a', 'b', 'c', 'd');
    const duplicate = [
      game('g1', 'a', 'b', '10:00', { standing: 'HF' }),
      game('g2', 'c', 'd', '11:00', { standing: 'HF' }),
      game('P1', winner('HF'), loser('HF'), '13:00'),
    ];
    expect(assign(duplicate, teams).P1).toBeNull();

    const standing: TeamReference = { type: 'standing', place: 1, groupName: 'G' };
    expect(assign([game('g', standing, 'a', '10:00')], teams).g).toBeNull();

    const unknown = [
      game('x', winner('y'), loser('y'), '10:00'),
      game('y', winner('x'), standing, '12:00'),
      game('z', rank(1, 'gone'), 'a', '14:00'),
    ];
    const result = assign(unknown, pool('a', 'b'));
    expect([result.x, result.y, result.z]).toEqual([null, null, null]);
  });

  it('does not use the result of a game that is not over yet', () => {
    const at = (time?: string) => [
      game('HF1', 'a', 'b', '10:00', { duration: 0 }), // 0: default duration of 70 minutes
      game('P1', winner('HF1'), 'c', time),
    ];
    expect(assign(at('11:10'), pool('a', 'b', 'c')).P1).toEqual(loser('HF1'));
    expect(assign(at('11:05'), pool('a', 'b', 'c')).P1).toBeNull();
    expect(assign(at(), pool('a', 'b', 'c')).P1).toBeNull();
    const untimed = at('12:00');
    untimed[0].data.startTime = undefined;
    expect(assign(untimed, pool('a', 'b', 'c')).P1).toBeNull();
  });

  it('leaves games without known teams open', () => {
    expect(assign([game('g', null, null, '10:00')])).toEqual({ g: null });
    expect(assign([game('g', 'a-1', null, '10:00')])).toEqual({ g: null });
  });

  it('reads the bracket from the progression edges of a new template', () => {
    const stages = [
      createStageNode('stage-a', 'f1', { name: 'A' }, { x: 0, y: 0 }),
      createStageNode('stage-b', 'f2', { name: 'B' }, { x: 0, y: 0 }),
    ];
    const games = [
      ...roundRobin('a'),
      ...roundRobin('b'),
      game('HF1', null, null, '14:00'),
      game('P1', null, null, '15:00'),
      game('X', null, null, '16:00'),
    ];
    const edges = [
      createStageToGameEdge('e1', 'stage-a', 1, 'HF1', 'home'),
      createStageToGameEdge('e2', 'stage-b', 2, 'HF1', 'away', 'B'),
      createGameToGameEdge('e3', 'HF1', 'winner', 'P1', 'home'),
      createGameToGameEdge('e4', 'b0', 'winner', 'P1', 'away'),
      createStageToGameEdge('e5', 'gone', 2, 'X', 'home'),
      createGameToGameEdge('e7', 'gone', 'winner', 'X', 'away'),
      { ...createGameToGameEdge('e6', 'stage-a', 'winner', 'X', 'away'), type: 'teamToGame' } as unknown as FlowEdge,
    ];
    const result = officialsOf(assignRefereesToGames(games, stages, SIX, edges));
    expect(result.HF1).toEqual({ type: 'rank', place: 3, stageId: 'stage-a', stageName: 'A' });
    expect(result.P1).toMatchObject({ type: 'rank', place: 2, stageName: 'A' });
    expect(result.X).toBeNull();
  });
});

describe('officials named by the built-in templates', () => {
  const variants = getAllTemplates()
    .filter((template) => template.id !== 'SWISS')
    .flatMap((template) => template.fieldOptions.map((fields) => [template.id, fields, template] as const));

  it.each(variants)('%s on %i field(s): a later run keeps every official', (_id, fieldCount, template) => {
    const teams = pool(...Array.from({ length: template.teamCount.min }, (_, i) => `t${i}`));
    const structure = generateTournament(teams, {
      template, fieldCount, startTime: '10:00', gameDuration: 30, breakDuration: 5,
    });
    for (const op of assignTeamsToTournamentGames(structure, teams)) {
      if (op.type !== 'assign_team') continue;
      structure.games.find((g) => g.id === op.gameId)!.data[`${op.slot}TeamId`] = op.teamId;
    }
    const first = assignRefereesToGames(structure.games, structure.stages, teams, structure.edges);

    // The button knows nothing of the template: it must see valid officials.
    const stages = structure.stages.map((stage) => ({
      ...stage, data: { ...stage.data, progressionMapping: undefined },
    }));
    expect(officialsOf(assignRefereesToGames(first, stages, teams, structure.edges))).toEqual(officialsOf(first));
  });
});

describe('gamesOverlap', () => {
  const data = (startTime?: string, duration?: number) => ({ startTime, duration }) as GameNodeData;

  it.each([
    ['10:00', 60, '10:59', 60, true],
    ['10:00', 60, '11:00', 60, false],
    ['11:00', 60, '10:00', 61, true],
    ['23:30', 60, '00:29', 60, true],
    ['23:30', 60, '00:30', 60, false],
    ['10:00', undefined, '11:09', undefined, true],
    [undefined, 60, '10:00', 60, false],
    ['10:00', 60, 'soon', 60, false],
  ])('%s+%s and %s+%s -> %s', (a, da, b, db, expected) => {
    expect(gamesOverlap(data(a, da), data(b, db))).toBe(expected);
    expect(gamesOverlap(data(b, db), data(a, da))).toBe(expected);
  });

});
