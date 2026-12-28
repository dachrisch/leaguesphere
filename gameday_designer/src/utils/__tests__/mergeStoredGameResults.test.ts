import { describe, expect, it } from 'vitest';
import type { FlowState, GameNode, GameNodeData } from '../../types/flowchart';
import type { GameResultsDisplay } from '../../types/designer';
import {
  mergeStoredGameResults,
  storedGameStatus,
} from '../mergeStoredGameResults';

const nodeData = (over: Partial<GameNodeData> = {}): GameNodeData => ({
  type: 'game',
  stage: 'Finalrunde',
  stageType: 'STANDARD',
  standing: 'HF1',
  fieldId: null,
  official: null,
  breakAfter: 0,
  homeTeamId: 't1',
  awayTeamId: 't2',
  homeTeamDynamic: null,
  awayTeamDynamic: null,
  ...over,
});

const node = (id: string, over: Partial<GameNodeData> = {}): GameNode => ({
  id,
  type: 'game',
  position: { x: 0, y: 0 },
  data: nodeData(over),
});

const state = (nodes: FlowState['nodes']): FlowState => ({
  nodes,
  edges: [],
  globalTeams: [],
  globalTeamGroups: [],
});

const input = (isHome: boolean, name: string, over: Record<string, unknown> = {}) => ({
  id: isHome ? 1 : 2,
  team: { id: isHome ? 1 : 2, name: '' },
  team_name: name,
  fh: isHome ? 1 : 0,
  sh: null,
  isHome,
  ...over,
});

const game = (over: Partial<GameResultsDisplay> = {}): GameResultsDisplay => ({
  id: 10,
  field: 1,
  scheduled: '10:00',
  status: 'beendet',
  designer_node_id: 'game-1',
  results: [],
  ...over,
});

describe('storedGameStatus', () => {
  it('maps completed, running and unplayed statuses', () => {
    expect(storedGameStatus('beendet')).toBe('COMPLETED');
    expect(storedGameStatus(' Completed ')).toBe('COMPLETED');
    expect(storedGameStatus('1. Halbzeit')).toBe('IN_PROGRESS');
    expect(storedGameStatus('2. Halbzeit')).toBe('IN_PROGRESS');
    expect(storedGameStatus('Gestartet')).toBe('IN_PROGRESS');
    expect(storedGameStatus('IN_PROGRESS')).toBe('IN_PROGRESS');
    expect(storedGameStatus('Geplant')).toBeNull();
    expect(storedGameStatus(undefined)).toBeNull();
  });
});

describe('mergeStoredGameResults', () => {
  it('returns the same state for empty games or no nodes', () => {
    const original = state([node('game-1')]);
    expect(mergeStoredGameResults(original, [])).toBe(original);
    expect(mergeStoredGameResults({ ...original, nodes: undefined as never }, [game()])).toEqual({
      ...original,
      nodes: undefined,
    });
  });

  it('keeps non-game nodes and unmatched nodes unchanged', () => {
    const field = {
      id: 'field-1',
      type: 'field' as const,
      position: { x: 0, y: 0 },
      data: { type: 'field' as const, name: 'Feld 1', order: 0 },
    };
    const original = state([
      field,
      node('swiss-r1-g1', { standing: 'Swiss R1-G1' }),
      node('unknown', { standing: 'Unknown' }),
    ]);
    const merged = mergeStoredGameResults(original, [game({ designer_node_id: 'other' })]);
    expect(merged).toBe(original);
  });

  it('merges scores, status and resolved teams from stored results', () => {
    const original = state([
      node('game-1', {
        homeTeamDynamic: { type: 'winner', matchName: 'VF1' },
        awayTeamDynamic: { type: 'rank', place: 1, stageId: 'stage-a', stageName: 'Gruppe A' },
      }),
      node('static', { standing: 'Spiel 1' }),
    ]);
    const merged = mergeStoredGameResults(original, [
      game({
        halftime_score: { home: 7, away: 3 },
        final_score: { home: 14, away: 10 },
        results: [input(true, 'Alpha'), input(false, 'Beta')],
      }),
    ]);

    const first = merged.nodes[0] as GameNode;
    expect(first.data.status).toBe('COMPLETED');
    expect(first.data.halftime_score).toEqual({ home: 7, away: 3 });
    expect(first.data.final_score).toEqual({ home: 14, away: 10 });
    expect(first.data.resolvedHomeTeam).toBe('Alpha');
    expect(first.data.resolvedAwayTeam).toBe('Beta');
    expect(merged.nodes[1]).toBe(original.nodes[1]);
  });

  it('computes missing scores and team names from result rows', () => {
    const original = state([
      node('game-1', {
        homeTeamDynamic: { type: 'winner', matchName: 'VF1' },
        awayTeamDynamic: { type: 'winner', matchName: 'VF2' },
      }),
    ]);
    const merged = mergeStoredGameResults(original, [
      game({
        status: '2. Halbzeit',
        results: [
          input(true, 'unused', {
            team_name: undefined,
            team: { id: 1, name: 'Alpha' },
            fh: 2,
            sh: 3,
          }),
          input(false, 'unused', {
            team_name: undefined,
            team: { id: 2, name: 'Beta' },
            fh: 1,
            sh: 4,
          }),
        ],
      }),
    ]);
    const first = merged.nodes[0] as GameNode;
    expect(first.data.status).toBe('IN_PROGRESS');
    expect(first.data.halftime_score).toEqual({ home: 2, away: 1 });
    expect(first.data.final_score).toEqual({ home: 5, away: 5 });
    expect(first.data.resolvedHomeTeam).toBe('Alpha');
    expect(first.data.resolvedAwayTeam).toBe('Beta');
  });

  it('handles missing team and score fields cleanly', () => {
    const original = state([
      node('game-1', {
        homeTeamDynamic: { type: 'winner', matchName: 'VF1' },
        awayTeamDynamic: { type: 'winner', matchName: 'VF2' },
      }),
    ]);
    const merged = mergeStoredGameResults(original, [
      game({
        results: [
          input(true, 'unused', {
            team_name: undefined,
            team: undefined,
            fh: null,
            sh: null,
          }),
          input(false, 'unused', {
            team_name: undefined,
            team: undefined,
            fh: null,
            sh: null,
          }),
        ],
      }),
    ]);
    const first = merged.nodes[0] as GameNode;
    expect(first.data.status).toBe('COMPLETED');
    expect(first.data.halftime_score).toEqual({ home: 0, away: 0 });
    expect(first.data.final_score).toEqual({ home: 0, away: 0 });
    expect(first.data.resolvedHomeTeam).toBeUndefined();
    expect(first.data.resolvedAwayTeam).toBeUndefined();
  });

  it('leaves unplayed games and unresolved score-less results untouched', () => {
    const original = state([
      node('game-1', {
        homeTeamDynamic: { type: 'winner', matchName: 'VF1' },
        awayTeamDynamic: { type: 'winner', matchName: 'VF2' },
      }),
    ]);
    const unplayed = mergeStoredGameResults(original, [
      game({ status: 'Geplant', results: [] }),
    ]);
    expect(unplayed).toBe(original);

    const noScores = mergeStoredGameResults(original, [
      game({ status: 'beendet', results: [] }),
    ]);
    const first = noScores.nodes[0] as GameNode;
    expect(first.data.status).toBe('COMPLETED');
    expect(first.data.final_score).toBeUndefined();
    expect(first.data.resolvedHomeTeam).toBeUndefined();
    expect(first.data.resolvedAwayTeam).toBeUndefined();

    const halfResult = mergeStoredGameResults(original, [
      game({ status: 'beendet', results: [input(true, 'Alpha')] }),
    ]);
    expect((halfResult.nodes[0] as GameNode).data.final_score).toBeUndefined();
  });

  it('matches legacy Swiss and unlinked rows by standing', () => {
    const original = state([
      node('swiss-r1-g1', { standing: 'Swiss R1-G1', homeTeamDynamic: { type: 'winner', matchName: 'x' } }),
      node('legacy-game', { standing: 'Spiel 1', homeTeamDynamic: { type: 'winner', matchName: 'x' } }),
      node('missing', { standing: 'Nirgends' }),
    ]);
    const merged = mergeStoredGameResults(original, [
      game({
        designer_node_id: undefined,
        stage: 'Swiss',
        standing: 'Swiss R1-G1',
        status: 'beendet',
        results: [],
      }),
      game({
        id: 11,
        designer_node_id: undefined,
        stage: 'Vorrunde',
        standing: 'Spiel 1',
        status: 'beendet',
        results: [input(true, 'Alpha'), input(false, 'Beta')],
      }),
      game({
        id: 12,
        designer_node_id: 'other',
        standing: 'Nirgends',
        status: 'beendet',
        results: [],
      }),
    ]);
    expect((merged.nodes[0] as GameNode).data.status).toBe('COMPLETED');
    expect((merged.nodes[1] as GameNode).data.resolvedHomeTeam).toBe('Alpha');
    expect(merged.nodes[2]).toBe(original.nodes[2]);
  });
});
