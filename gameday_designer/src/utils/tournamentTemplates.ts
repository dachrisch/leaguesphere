/**
 * Tournament Templates
 *
 * Predefined tournament formats for different team counts.
 * Each template defines the complete structure: fields, stages, and progression modes.
 */

import type { GameOutcomeSource, StageRankSource } from '../types/progressionMapping';
import type { TournamentTemplate } from '../types/tournament';
export type { TournamentTemplate };
import { DEFAULT_START_TIME, DEFAULT_GAME_DURATION } from './tournamentConstants';
import i18n from '../i18n/config';

const GROUP_A = 0;
const GROUP_B = 1;

/** The team that finishes on `place` (1-based) in a group of the first stage. */
const groupPlace = (place: number, group: number): StageRankSource => ({
  type: 'rank',
  sourceIndex: place - 1,
  sourceStageIndex: 0,
  sourceGroupIndex: group,
});
const winnerOf = (sourceStanding: string): GameOutcomeSource => ({ type: 'winner', sourceStanding });
const loserOf = (sourceStanding: string): GameOutcomeSource => ({ type: 'loser', sourceStanding });

/**
 * F6-2-2 Format: 6 Teams - 2 Groups of 3
 *
 * Structure:
 * - Group Stage: 2 groups of 3 teams (round robin)
 * - Semifinals: Top 2 from each group (4 teams, single elimination)
 *   crossed over: 1st A vs 2nd B, 1st B vs 2nd A
 * - Final: winners of the semifinals; 3rd Place Match: losers of the semifinals
 * - The group thirds are out, so they officiate the playoffs
 */
export const TEMPLATE_F6_2_2: TournamentTemplate = {
  id: 'F6-2-2',
  name: i18n.t('ui:templateName.f6_2_2'),
  teamCount: { min: 6, max: 6, exact: 6 },
  fieldOptions: [1, 2],
  stages: [
    {
      name: 'Group Stage',
      category: 'preliminary',
      stageType: 'RANKING', // the playoffs reference the group ranks
      progressionMode: 'round_robin',
      config: { mode: 'round_robin', teamCount: 3, doubleRound: false },
      fieldAssignment: 'split', // Group A → Field 1, Group B → Field 2
      splitCount: 2,
    },
    {
      name: 'Playoffs',
      category: 'final',
      stageType: 'STANDARD',
      progressionMode: 'placement',
      config: { mode: 'placement', positions: 4, format: 'single_elimination' },
      fieldAssignment: 'spread', // spread playoff rounds over the fields
      progressionMapping: {
        'SF1': {
          home: groupPlace(1, GROUP_A),
          away: groupPlace(2, GROUP_B),
          official: groupPlace(3, GROUP_A),
        },
        'SF2': {
          home: groupPlace(1, GROUP_B),
          away: groupPlace(2, GROUP_A),
          official: groupPlace(3, GROUP_B),
        },
        '3rd Place': {
          home: loserOf('SF1'),
          away: loserOf('SF2'),
          official: groupPlace(3, GROUP_A),
        },
        'Final': {
          home: winnerOf('SF1'),
          away: winnerOf('SF2'),
          official: groupPlace(3, GROUP_B),
        },
      },
    },
  ],
  timing: {
    firstGameStartTime: DEFAULT_START_TIME,
    defaultGameDuration: DEFAULT_GAME_DURATION,
    defaultBreakBetweenGames: 10,
  },
};

/**
 * F8-2-3 Format: 8 Teams - 2 Groups of 4
 *
 * Structure:
 * - Group Stage: 2 groups of 4 teams (round robin)
 * - Playoffs: quarterfinals cross the group ranks (1A-4B, 2B-3A, 1B-4A, 2A-3B),
 *   then semifinals, final and 3rd place match
 * - 3rd/5th Place: Consolation matches between the quarterfinal losers
 * - Playoff games spread over every available field in dependency rounds, so
 *   every official is a team that does not play in that game
 */
export const TEMPLATE_F8_2_3: TournamentTemplate = {
  id: 'F8-2-3',
  name: i18n.t('ui:templateName.f8_2_3'),
  teamCount: { min: 8, max: 8, exact: 8 },
  fieldOptions: [1, 2, 3],
  stages: [
    {
      name: 'Group Stage',
      category: 'preliminary',
      stageType: 'RANKING', // the playoffs reference the group ranks
      progressionMode: 'round_robin',
      config: { mode: 'round_robin', teamCount: 4, doubleRound: false },
      fieldAssignment: 'split',
      splitCount: 2,
    },
    {
      name: 'Playoffs',
      category: 'final',
      stageType: 'STANDARD',
      progressionMode: 'placement',
      config: { mode: 'placement', positions: 8, format: 'single_elimination' },
      fieldAssignment: 'spread',
      progressionMapping: {
        'QF1': {
          home: groupPlace(1, GROUP_A),
          away: groupPlace(4, GROUP_B),
          official: groupPlace(2, GROUP_A),
        },
        'QF2': {
          home: groupPlace(2, GROUP_B),
          away: groupPlace(3, GROUP_A),
          official: groupPlace(3, GROUP_B),
        },
        'QF3': {
          home: groupPlace(1, GROUP_B),
          away: groupPlace(4, GROUP_A),
          official: loserOf('QF1'),
        },
        'QF4': {
          home: groupPlace(2, GROUP_A),
          away: groupPlace(3, GROUP_B),
          official: loserOf('QF2'),
        },
        'SF1': {
          home: winnerOf('QF1'),
          away: winnerOf('QF2'),
          official: loserOf('QF3'),
        },
        'SF2': {
          home: winnerOf('QF3'),
          away: winnerOf('QF4'),
          official: loserOf('QF4'),
        },
        '3rd Place': {
          home: loserOf('SF1'),
          away: loserOf('SF2'),
          official: loserOf('QF1'),
        },
        'Final': {
          home: winnerOf('SF1'),
          away: winnerOf('SF2'),
          official: loserOf('QF2'),
        },
      },
    },
    {
      name: '3rd/5th Place',
      category: 'placement',
      stageType: 'STANDARD',
      progressionMode: 'placement',
      config: { mode: 'placement', positions: 4, format: 'single_elimination' },
      fieldAssignment: 'spread',
      progressionMapping: {
        '3rd/5th SF1': {
          home: loserOf('QF1'),
          away: loserOf('QF2'),
          official: winnerOf('QF3'),
        },
        '3rd/5th SF2': {
          home: loserOf('QF3'),
          away: loserOf('QF4'),
          official: winnerOf('QF1'),
        },
        '3rd/5th 3rd Place': {
          home: loserOf('3rd/5th SF1'),
          away: loserOf('3rd/5th SF2'),
          official: winnerOf('QF2'),
        },
        '3rd/5th Final': {
          home: winnerOf('3rd/5th SF1'),
          away: winnerOf('3rd/5th SF2'),
          official: winnerOf('QF4'),
        },
      },
    },
  ],
  timing: {
    firstGameStartTime: DEFAULT_START_TIME,
    defaultGameDuration: DEFAULT_GAME_DURATION,
    defaultBreakBetweenGames: 10,
  },
};

/**
 * SWISS Format: Swiss-system rounds for any team count (#1970, JLT Flag 2026 rules).
 *
 * Structure:
 * - No fixed bracket: pairings resolve per round from the seed list + live
 *   standings via SwissRoundResolver (top half vs bottom half per points
 *   group, lowest-seed floaters, bye to lowest-ranked team without one).
 * - Setup (seeds + rounds + fields + duration) and round generation run
 *   through the Swiss API, not the static node generator — this entry only
 *   makes the format discoverable in the template library.
 */
export const TEMPLATE_SWISS: TournamentTemplate = {
  id: 'SWISS',
  name: i18n.t('ui:templateName.swiss'),
  teamCount: { min: 4, max: 16 },
  fieldOptions: [1, 2, 3, 4],
  stages: [
    {
      name: 'Swiss Rounds',
      category: 'preliminary',
      stageType: 'STANDARD',
      progressionMode: 'swiss',
      config: { mode: 'swiss', rounds: 4, seedOrder: [], byePoints: 2 },
      fieldAssignment: 'all',
    },
  ],
  timing: {
    firstGameStartTime: DEFAULT_START_TIME,
    defaultGameDuration: 30,
    defaultBreakBetweenGames: 10,
  },
};

/**
 * Get all available tournament templates
 */
export function getAllTemplates(): TournamentTemplate[] {
  return [TEMPLATE_F6_2_2, TEMPLATE_F8_2_3, TEMPLATE_SWISS];
}

/**
 * Get tournament templates that support a specific team count
 *
 * @param teamCount - Number of teams
 * @returns Array of compatible templates
 */
export function getTemplatesForTeamCount(teamCount: number): TournamentTemplate[] {
  return getAllTemplates().filter(
    (t) => teamCount >= t.teamCount.min && teamCount <= t.teamCount.max
  );
}
