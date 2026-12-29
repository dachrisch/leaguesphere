import { describe, expect, it } from 'vitest';
import type { GameNode } from '../../types/flowchart';
import type { GameResultsDisplay } from '../../types/designer';
import { resolveGameInfoId } from '../listDesignerApp.helpers';

const node = (id: string, standing = 'Spiel 1'): GameNode => ({
  id,
  type: 'game',
  position: { x: 0, y: 0 },
  data: {
    type: 'game',
    stage: 'Vorrunde',
    stageType: 'STANDARD',
    standing,
    fieldId: null,
    official: null,
    breakAfter: 0,
    homeTeamId: null,
    awayTeamId: null,
    homeTeamDynamic: null,
    awayTeamDynamic: null,
  },
});

const game = (overrides: Partial<GameResultsDisplay>): GameResultsDisplay => ({
  id: 1,
  field: 1,
  scheduled: '10:00',
  status: 'PUBLISHED',
  results: [],
  ...overrides,
});

describe('resolveGameInfoId', () => {
  it('uses the designer node link when present', () => {
    const games = [game({ id: 33, designer_node_id: 'game-abc' })];
    expect(resolveGameInfoId(node('game-abc'), games)).toBe(33);
  });

  it('falls back to the Swiss standing for legacy Swiss rows', () => {
    const games = [
      game({ id: 44, designer_node_id: '', stage: 'Swiss', standing: 'Swiss R2-G1' }),
    ];
    expect(resolveGameInfoId(node('swiss-r2-g1', 'Swiss R2-G1'), games)).toBe(44);
  });

  it('returns null for an unlinked non-Swiss node', () => {
    const games = [game({ id: 44, designer_node_id: '' })];
    expect(resolveGameInfoId(node('game-abc'), games)).toBeNull();
  });

  it('returns null when a Swiss node has no matching row', () => {
    const games = [
      game({ id: 44, designer_node_id: '', stage: 'Swiss', standing: 'Swiss R3-G1' }),
    ];
    expect(resolveGameInfoId(node('swiss-r2-g1', 'Swiss R2-G1'), games)).toBeNull();
  });
});
