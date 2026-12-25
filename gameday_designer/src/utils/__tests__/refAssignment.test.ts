import { describe, expect, it } from 'vitest';
import type { GameNodeData, GlobalTeam, StageNodeData } from '../../types/flowchart';
import { createGameNodeInStage, createStageNode } from '../../types/flowchart';
import { assignRefereesToGames } from '../refAssignment';

const teams = ['t1', 't2', 't3', 't4', 't5', 't6'].map(
  (id, order): GlobalTeam => ({ id, label: id, groupId: null, order })
);
const game = (id: string, home: string | null, away: string | null, data: Partial<GameNodeData> = {}) =>
  createGameNodeInStage(id, 'stage', { standing: id, homeTeamId: home, awayTeamId: away, ...data });
const officials = (games: ReturnType<typeof game>[], stageData: Partial<StageNodeData> = {}, pool = teams) =>
  assignRefereesToGames(games, [createStageNode('stage', 'field', { name: 'Stage', ...stageData })], pool).map(
    (g) => g.data.official
  );
const team = (name: string) => ({ type: 'static', name });

describe('assignRefereesToGames', () => {
  it('spreads the games over the teams that do not play', () => {
    expect(officials([game('g1', 't1', 't2'), game('g2', 't1', 't2')])).toEqual([team('t3'), team('t4')]);
  });

  it('skips teams that play or officiate at the same time', () => {
    const slot = { startTime: '10:00', duration: 60 };
    expect(officials([game('g1', 't1', 't2', slot), game('g2', 't3', 't4', slot)])).toEqual([team('t5'), team('t6')]);
  });

  it('falls back to the default duration when a game has none', () => {
    const slot = { startTime: '10:00', duration: undefined };
    const games = [game('g1', 't1', 't2', slot), game('g2', 't3', 't4', { ...slot, startTime: '11:00' })];
    games.forEach((g) => delete g.data.duration);
    expect(officials(games)).toEqual([team('t5'), team('t6')]);
  });

  it('lets a team officiate right before its own game', () => {
    const games = [
      game('g1', 't1', 't2', { startTime: '10:00', duration: 60 }),
      game('g2', 't3', 't4', { startTime: '11:00', duration: 60 }),
    ];
    expect(officials(games)[0]).toEqual(team('t3'));
  });

  it('leaves a game without a free team or without known teams open', () => {
    expect(officials([game('g1', 't1', 't2')], {}, teams.slice(0, 2))).toEqual([null]);
    expect(officials([game('g1', 't1', null), game('g2', null, 't1')])).toEqual([null, null]);
  });

  it('takes the official a template names', () => {
    const source = { type: 'winner' as const, sourceStanding: 'g0' };
    const official = (value: object) =>
      officials([game('g1', null, null)], {
        progressionMapping: { g1: { home: source, away: source, official: value as typeof source } },
      });

    expect(official(source)).toEqual([{ type: 'winner', matchName: 'g0' }]);
    expect(official({ type: 'rank', sourceIndex: 2, sourceStageId: 'stage' })).toEqual([
      { type: 'rank', place: 3, stageId: 'stage', stageName: 'Stage' },
    ]);
    expect(official({ type: 'rank', sourceIndex: 2, sourceStageId: 'gone' })).toEqual([null]);
  });
});
