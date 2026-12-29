import { describe, expect, it } from 'vitest';
import type { GameNode, GlobalTeam } from '../../types/flowchart';
import type { TournamentTemplate } from '../../types/tournament';
import { parseTime } from '../timeCalculation';
import { generateTournament, spreadRoundByStanding } from '../tournamentGenerator';
import { TEMPLATE_F6_2_2, TEMPLATE_F8_2_3 } from '../tournamentTemplates';

const teams = Array.from({ length: 8 }, (_, index): GlobalTeam => ({
  id: `t${index + 1}`,
  label: `Team ${index + 1}`,
  groupId: null,
  order: index,
}));

const game = (games: GameNode[], standing: string): GameNode => {
  const found = games.find((entry) => entry.data.standing === standing);
  expect(found, standing).toBeDefined();
  return found as GameNode;
};

describe('spreadRoundByStanding', () => {
  it('returns level 0 for every standing without a mapping', () => {
    expect([...spreadRoundByStanding(undefined, ['A', 'B'])]).toEqual([
      ['A', 0],
      ['B', 0],
    ]);
  });

  it('adds a round for same-stage game sources and ignores rank, index and missing keys', () => {
    const levels = spreadRoundByStanding(
      {
        C: {
          home: { type: 'winner', sourceStanding: 'B' },
          away: { type: 'winner', sourceStanding: 'A' },
        },
        B: {
          home: { type: 'winner', sourceStanding: 'A' },
          away: { type: 'rank', sourceIndex: 0, sourceStageIndex: 0 },
        },
        A: {
          home: { type: 'rank', sourceIndex: 0, sourceStageIndex: 0 },
          away: { type: 'winner', sourceIndex: 0 },
          official: {
            type: 'winner',
            sourceStanding: 'not-in-stage',
          },
        },
        missing: {
          home: { type: 'winner', sourceStanding: 'A' },
          away: { type: 'winner', sourceStanding: 'A' },
        },
      },
      ['A', 'B', 'C']
    );
    expect(levels.get('A')).toBe(0);
    expect(levels.get('B')).toBe(1);
    expect(levels.get('C')).toBe(2);
    expect(levels.has('missing')).toBe(false);
  });
});

describe('spread tournaments', () => {
  it('spreads the 8-team playoff rounds over two fields and fits the day', () => {
    const result = generateTournament(teams, {
      template: TEMPLATE_F8_2_3,
      fieldCount: 2,
      startTime: '09:00',
      gameDuration: 15,
      breakDuration: 5,
    });

    expect(result.games).toHaveLength(24);
    const qf1 = game(result.games, 'QF1');
    const qf2 = game(result.games, 'QF2');
    const qf3 = game(result.games, 'QF3');
    const sf1 = game(result.games, 'SF1');
    const sf2 = game(result.games, 'SF2');
    const final = game(result.games, 'Final');

    expect(qf1.data.startTime).toBe(qf2.data.startTime);
    expect(sf1.data.startTime).toBe(sf2.data.startTime);
    expect(final.data.startTime).toBe('12:00');
    expect(parseTime(sf1.data.startTime as string)).toBeGreaterThan(
      parseTime(qf3.data.startTime as string)
    );
    expect(qf1.parentId).toBe(sf1.parentId);
    expect(qf3.parentId).toBe(qf1.parentId);
    expect(qf2.parentId).toBe(sf2.parentId);
    expect(final.parentId).toBe(sf1.parentId);
  });

  it('leaves no empty stage on an unused third field', () => {
    const result = generateTournament(teams, {
      template: TEMPLATE_F8_2_3,
      fieldCount: 3,
      startTime: '09:00',
      gameDuration: 15,
      breakDuration: 5,
    });
    const thirdField = result.fields[2].id;
    expect(result.stages.some((stage) => stage.parentId === thirdField)).toBe(false);
    expect(result.games).toHaveLength(24);
  });

  it('spreads the 6-team semifinals and finals over two fields', () => {
    const result = generateTournament(teams.slice(0, 6), {
      template: TEMPLATE_F6_2_2,
      fieldCount: 2,
      startTime: '09:00',
      gameDuration: 15,
      breakDuration: 5,
    });
    const sf1 = game(result.games, 'SF1');
    const sf2 = game(result.games, 'SF2');
    const final = game(result.games, 'Final');
    const third = game(result.games, '3rd Place');
    expect(sf1.data.startTime).toBe(sf2.data.startTime);
    expect(final.data.startTime).toBe(third.data.startTime);
    expect(parseTime(final.data.startTime as string)).toBeGreaterThan(parseTime(sf1.data.startTime as string));
  });

  it('places a numeric fieldAssignment stage on that field', () => {
    const numeric: TournamentTemplate = {
      id: 'NUMERIC',
      name: 'Numeric',
      teamCount: { min: 2, max: 2, exact: 2 },
      fieldOptions: [1, 2],
      stages: [
        {
          name: 'Field 2 stage',
          category: 'preliminary',
          stageType: 'STANDARD',
          progressionMode: 'manual',
          config: { mode: 'manual' },
          fieldAssignment: 1,
        },
      ],
      timing: {
        firstGameStartTime: '10:00',
        defaultGameDuration: 30,
        defaultBreakBetweenGames: 5,
      },
    };

    const result = generateTournament(teams.slice(0, 2), {
      template: numeric,
      fieldCount: 2,
      startTime: '10:00',
    });

    expect(result.stages).toHaveLength(1);
    expect(result.stages[0].parentId).toBe(result.fields[1].id);
  });

  it('keeps an empty spread stage when its mode generates no games', () => {
    const manual: TournamentTemplate = {
      id: 'MANUAL',
      name: 'Manual',
      teamCount: { min: 2, max: 2, exact: 2 },
      fieldOptions: [1, 2],
      stages: [
        {
          name: 'Manual stage',
          category: 'preliminary',
          stageType: 'STANDARD',
          progressionMode: 'manual',
          config: { mode: 'manual' },
          fieldAssignment: 'spread',
        },
      ],
      timing: {
        firstGameStartTime: '10:00',
        defaultGameDuration: 30,
        defaultBreakBetweenGames: 5,
      },
    };
    const result = generateTournament(teams.slice(0, 2), {
      template: manual,
      fieldCount: 2,
      startTime: '10:00',
    });
    expect(result.stages).toHaveLength(1);
    expect(result.games).toEqual([]);
  });
});
