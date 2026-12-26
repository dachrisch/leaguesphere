import { describe, expect, it } from 'vitest';
import { translateGeneratedName, translateTournamentNames } from '../tournamentNames';
import { createGameNodeInStage } from '../../types/flowchart';

describe('tournamentNames', () => {
  it('keeps names no template generates', () => {
    expect(translateGeneratedName('Trostrunde')).toBe('Trostrunde');
    expect(translateGeneratedName('Group Stage 12')).toBe('Group Stage 12');
  });

  it('keeps static and missing officials', () => {
    const official = { type: 'static' as const, name: 'SF1' };
    const games = [
      createGameNodeInStage('g1', 's1', { standing: 'SF1', official }),
      createGameNodeInStage('g2', 's1', { standing: 'SF2' }),
    ];

    const { games: named } = translateTournamentNames({ fields: [], stages: [], games, edges: [] });

    expect(named.map((game) => game.data.official)).toEqual([official, null]);
  });
});
