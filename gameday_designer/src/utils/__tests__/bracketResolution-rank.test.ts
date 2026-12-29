import { describe, expect, it } from 'vitest';
import type { FlowNode, GameNode } from '../../types/flowchart';
import { resolveBracketReferences } from '../bracketResolution';

describe('resolveBracketReferences with rank references', () => {
  it('keeps a stored resolved team for non-winner/loser references', () => {
    const final: GameNode = {
      id: 'final',
      type: 'game',
      position: { x: 0, y: 0 },
      data: {
        type: 'game',
        stage: 'Finalrunde',
        stageType: 'STANDARD',
        standing: 'Final',
        fieldId: null,
        official: null,
        breakAfter: 0,
        homeTeamId: null,
        awayTeamId: null,
        homeTeamDynamic: { type: 'rank', place: 1, stageId: 'stage-a', stageName: 'Gruppe A' },
        awayTeamDynamic: { type: 'groupRank', place: 2, groupName: 'B', stageId: 'stage-g', stageName: 'Gruppe' },
        resolvedHomeTeam: 'Alpha',
        resolvedAwayTeam: 'Beta',
      },
    };
    const result = resolveBracketReferences([final], []);
    expect(result[0]).toBe(final as FlowNode);
  });

  it('handles non-game nodes and unresolved winner references', () => {
    const field: FlowNode = {
      id: 'field-1',
      type: 'field',
      position: { x: 0, y: 0 },
      data: { type: 'field', name: 'Feld 1', order: 0 },
    };
    const missing: GameNode = {
      id: 'final',
      type: 'game',
      position: { x: 0, y: 0 },
      data: {
        type: 'game',
        stage: 'Finalrunde',
        stageType: 'STANDARD',
        standing: 'Final',
        fieldId: null,
        official: null,
        breakAfter: 0,
        homeTeamId: null,
        awayTeamId: null,
        homeTeamDynamic: { type: 'winner', matchName: 'missing' },
        awayTeamDynamic: null,
      },
    };
    const result = resolveBracketReferences([field, missing], []);
    expect(result[0]).toBe(field);
    expect((result[1] as GameNode).data.resolvedHomeTeam).toBeUndefined();
  });
});
