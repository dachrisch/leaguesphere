import { describe, it, expect, vi, afterEach } from 'vitest';
import { resolveBracketReferences } from '../bracketResolution';
import type { FlowNode, GameNode, GlobalTeam } from '../../types/flowchart';
import type { TeamReference } from '../../types/designer';

/**
 * Characterization tests for resolveBracketReferences.
 *
 * These pin the current behaviour of winner/loser reference resolution so the
 * complexity refactor of the internal `resolveTeam` helper cannot change it.
 */

const makeTeam = (id: string, label: string): GlobalTeam => ({
  id,
  label,
  groupId: null,
  order: 0,
});

const makeGame = (overrides: Partial<GameNode['data']> & { id: string }): GameNode => {
  const { id, ...data } = overrides;
  return {
    id,
    type: 'game',
    position: { x: 0, y: 0 },
    data: {
      type: 'game',
      stage: 'Final',
      stageType: 'STANDARD',
      standing: 'Final',
      fieldId: null,
      official: null,
      breakAfter: 0,
      homeTeamId: null,
      awayTeamId: null,
      homeTeamDynamic: null,
      awayTeamDynamic: null,
      ...data,
    },
  };
};

const winnerOf = (matchName: string): TeamReference => ({ type: 'winner', matchName });
const loserOf = (matchName: string): TeamReference => ({ type: 'loser', matchName });

afterEach(() => {
  vi.restoreAllMocks();
});

describe('resolveBracketReferences', () => {
  it('returns the input unchanged when arguments are not arrays', () => {
    // @ts-expect-error deliberately invalid input
    expect(resolveBracketReferences(null, [])).toEqual([]);
    const nodes = [makeGame({ id: 'g1' })];
    // @ts-expect-error deliberately invalid input
    expect(resolveBracketReferences(nodes, null)).toBe(nodes);
  });

  it('resolves a winner reference from a completed game by score', () => {
    vi.spyOn(console, 'log').mockImplementation(() => {});
    const teams = [makeTeam('t1', 'Team One'), makeTeam('t2', 'Team Two')];
    const source = makeGame({
      id: 'sf1',
      standing: 'HF1',
      status: 'COMPLETED',
      final_score: { home: 10, away: 5 },
      homeTeamId: 't1',
      awayTeamId: 't2',
    });
    const final = makeGame({
      id: 'final',
      standing: 'Final',
      homeTeamDynamic: winnerOf('HF1'),
    });

    const result = resolveBracketReferences([source, final] as FlowNode[], teams) as GameNode[];
    const resolvedFinal = result.find((n) => n.id === 'final')!;
    expect(resolvedFinal.data.resolvedHomeTeam).toBe('Team One');
  });

  it('resolves a loser reference to the opposite side of the winner', () => {
    vi.spyOn(console, 'log').mockImplementation(() => {});
    const teams = [makeTeam('t1', 'Team One'), makeTeam('t2', 'Team Two')];
    const source = makeGame({
      id: 'sf1',
      standing: 'HF1',
      status: 'Beendet',
      final_score: { home: 10, away: 5 },
      homeTeamId: 't1',
      awayTeamId: 't2',
    });
    const final = makeGame({
      id: 'final',
      standing: 'Final',
      awayTeamDynamic: loserOf('HF1'),
    });

    const result = resolveBracketReferences([source, final] as FlowNode[], teams) as GameNode[];
    const resolvedFinal = result.find((n) => n.id === 'final')!;
    expect(resolvedFinal.data.resolvedAwayTeam).toBe('Team Two');
  });

  it('returns "Tie" when the referenced game is a draw', () => {
    vi.spyOn(console, 'log').mockImplementation(() => {});
    const teams = [makeTeam('t1', 'Team One'), makeTeam('t2', 'Team Two')];
    const source = makeGame({
      id: 'sf1',
      standing: 'HF1',
      status: 'COMPLETED',
      final_score: { home: 7, away: 7 },
      homeTeamId: 't1',
      awayTeamId: 't2',
    });
    const final = makeGame({
      id: 'final',
      standing: 'Final',
      homeTeamDynamic: winnerOf('HF1'),
    });

    const result = resolveBracketReferences([source, final] as FlowNode[], teams) as GameNode[];
    const resolvedFinal = result.find((n) => n.id === 'final')!;
    expect(resolvedFinal.data.resolvedHomeTeam).toBe('Tie');
  });

  it('leaves the reference unresolved when the source game is not completed', () => {
    vi.spyOn(console, 'log').mockImplementation(() => {});
    const teams = [makeTeam('t1', 'Team One'), makeTeam('t2', 'Team Two')];
    const source = makeGame({
      id: 'sf1',
      standing: 'HF1',
      status: 'Geplant',
      final_score: { home: 10, away: 5 },
      homeTeamId: 't1',
      awayTeamId: 't2',
    });
    const final = makeGame({
      id: 'final',
      standing: 'Final',
      homeTeamDynamic: winnerOf('HF1'),
    });

    const result = resolveBracketReferences([source, final] as FlowNode[], teams);
    // No change -> original array returned, resolvedHomeTeam stays undefined.
    const resolvedFinal = (result as GameNode[]).find((n) => n.id === 'final')!;
    expect(resolvedFinal.data.resolvedHomeTeam).toBeUndefined();
  });

  it('falls back to the team id when no label can be resolved', () => {
    vi.spyOn(console, 'log').mockImplementation(() => {});
    const source = makeGame({
      id: 'sf1',
      standing: 'HF1',
      status: 'COMPLETED',
      final_score: { home: 10, away: 5 },
      homeTeamId: 'unknown-id',
    });
    const final = makeGame({
      id: 'final',
      standing: 'Final',
      homeTeamDynamic: winnerOf('HF1'),
    });

    const result = resolveBracketReferences([source, final] as FlowNode[], []) as GameNode[];
    const resolvedFinal = result.find((n) => n.id === 'final')!;
    expect(resolvedFinal.data.resolvedHomeTeam).toBe('unknown-id');
  });

  it('falls back to "TBD" when the winning side has no id and no label', () => {
    vi.spyOn(console, 'log').mockImplementation(() => {});
    // Completed game with no home team id and an empty team map: the winner
    // cannot be named, so pickResolvedLabel exhausts its chain to 'TBD'.
    const source = makeGame({
      id: 'sf1',
      standing: 'HF1',
      status: 'COMPLETED',
      final_score: { home: 10, away: 5 },
      homeTeamId: null,
      awayTeamId: null,
    });
    const final = makeGame({
      id: 'final',
      standing: 'Final',
      homeTeamDynamic: winnerOf('HF1'),
    });

    const result = resolveBracketReferences([source, final] as FlowNode[], []) as GameNode[];
    const resolvedFinal = result.find((n) => n.id === 'final')!;
    expect(resolvedFinal.data.resolvedHomeTeam).toBe('TBD');
  });

  it('returns null (no change) for a reference with no matchName', () => {
    vi.spyOn(console, 'log').mockImplementation(() => {});
    const malformed = { type: 'winner' } as unknown as TeamReference;
    const final = makeGame({
      id: 'final',
      standing: 'Final',
      homeTeamDynamic: malformed,
    });
    const result = resolveBracketReferences([final] as FlowNode[], []);
    expect(result).toEqual([final]);
  });

  it('resolves nested references across multiple passes (SF -> Final)', () => {
    vi.spyOn(console, 'log').mockImplementation(() => {});
    const teams = [makeTeam('t1', 'Team One'), makeTeam('t2', 'Team Two')];
    const sf1 = makeGame({
      id: 'sf1',
      standing: 'HF1',
      status: 'COMPLETED',
      final_score: { home: 10, away: 5 },
      homeTeamId: 't1',
      awayTeamId: 't2',
    });
    const sf2 = makeGame({
      id: 'sf2',
      standing: 'HF2',
      status: 'COMPLETED',
      final_score: { home: 3, away: 8 },
      homeTeamId: 't1',
      awayTeamId: 't2',
    });
    const final = makeGame({
      id: 'final',
      standing: 'Final',
      homeTeamDynamic: winnerOf('HF1'),
      awayTeamDynamic: winnerOf('HF2'),
    });

    const result = resolveBracketReferences([sf1, sf2, final] as FlowNode[], teams) as GameNode[];
    const resolvedFinal = result.find((n) => n.id === 'final')!;
    // HF1 home win -> Team One; HF2 away win -> Team Two.
    expect(resolvedFinal.data.resolvedHomeTeam).toBe('Team One');
    expect(resolvedFinal.data.resolvedAwayTeam).toBe('Team Two');
  });
});