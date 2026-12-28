import type { TFunction } from 'i18next';
import type { StageNode } from '../types/flowchart';

/**
 * The stage name shown in the designer header.
 *
 * Generated Swiss rounds are stored with the canonical `Round N` name (the
 * backend seeds them that way); render that generated name in the active
 * language, while a name the organizer edited stays untouched.
 */
export function stageDisplayName(
  stage: Pick<StageNode, 'data'>,
  t: TFunction,
): string {
  const round = stage.data.swissRound;
  if (round !== undefined && stage.data.name === `Round ${round}`) {
    return t('ui:swiss.roundName', { n: round });
  }
  return stage.data.name;
}
