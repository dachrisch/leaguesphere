/**
 * Display names for generated tournaments.
 *
 * The templates, the bracket edges and the referee assignment identify stages
 * and games by fixed names such as 'SF1' or '3rd Place'. The schedule shows the
 * names in the app's language, so they are translated in one step, once the
 * structure is complete, together with the officials that refer to them. The
 * progression edges connect nodes by ID and take the names from the nodes.
 */

import type { GameNode } from '../types/flowchart';
import type { TeamReference } from '../types/designer';
import type { TournamentStructure } from './tournamentGenerator';
import i18n from '../i18n/config';

const FIXED_NAMES: Record<string, () => string> = {
  Playoffs: () => i18n.t('domain:generatedName.playoffs'),
  Final: () => i18n.t('domain:generatedName.final'),
  '3rd Place': () => i18n.t('domain:generatedName.thirdPlace'),
  // The quarterfinal losers play for places 5 to 8.
  '3rd/5th Place': () => i18n.t('domain:generatedName.places5to8'),
  '3rd/5th Final': () => i18n.t('domain:generatedName.fifthPlace'),
  '3rd/5th 3rd Place': () => i18n.t('domain:generatedName.seventhPlace'),
};

const NUMBERED_NAMES: Array<[RegExp, (match: RegExpMatchArray) => string]> = [
  [/^Group Stage ([A-Z])$/, ([, group]) => i18n.t('domain:generatedName.groupStage', { group })],
  [/^([A-Z]) Game (\d+)$/, ([, group, number]) => i18n.t('domain:generatedName.groupGame', { group, number })],
  [/^QF(\d)$/, ([, number]) => i18n.t('domain:generatedName.quarterfinal', { number })],
  [/^SF(\d)$/, ([, number]) => i18n.t('domain:generatedName.semifinal', { number })],
  [/^3rd\/5th SF(\d)$/, ([, number]) => i18n.t('domain:generatedName.placementSemifinal', { number })],
];

/** The name to show for a generated stage or game; other names stay as they are. */
export function translateGeneratedName(name: string): string {
  if (name in FIXED_NAMES) return FIXED_NAMES[name]();
  for (const [pattern, translate] of NUMBERED_NAMES) {
    const match = name.match(pattern);
    if (match) return translate(match);
  }
  return name;
}

function translateReference(reference: TeamReference | null): TeamReference | null {
  switch (reference?.type) {
    case 'winner':
    case 'loser':
      return { ...reference, matchName: translateGeneratedName(reference.matchName) };
    case 'rank':
      return { ...reference, stageName: translateGeneratedName(reference.stageName) };
    default:
      return reference;
  }
}

/** Copy of the structure with translated stage, game and official names. */
export function translateTournamentNames(structure: TournamentStructure): TournamentStructure {
  return {
    ...structure,
    stages: structure.stages.map((stage) => ({
      ...stage,
      data: { ...stage.data, name: translateGeneratedName(stage.data.name) },
    })),
    games: structure.games.map(
      (game): GameNode => ({
        ...game,
        data: {
          ...game.data,
          standing: translateGeneratedName(game.data.standing),
          official: translateReference(game.data.official),
        },
      })
    ),
  };
}
