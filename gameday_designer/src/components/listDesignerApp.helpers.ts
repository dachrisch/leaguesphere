/**
 * Pure helpers for ListDesignerApp (extracted so the component file stays within
 * the source-size budget). Behavior is identical to the previous inline code.
 */

import type { GameNode, GlobalTeam } from '../types/flowchart';
import type { GameResultsDisplay } from '../types/designer';

export type TeamSelectionContext = {
  slotId: string;
  side: 'home' | 'away' | 'official' | 'group' | 'replace';
};

/** Published/locked gamedays disable structural edits (anything not DRAFT). */
export function computeIsLocked(metadata: { status?: string } | null | undefined): boolean {
  return metadata?.status ? metadata.status !== 'DRAFT' : false;
}

/** Resolve a game's home/away team label from the global team pool. */
export function gameTeamName(
  game: GameNode | null,
  globalTeams: GlobalTeam[],
  slot: 'home' | 'away'
): string {
  if (!game) return '';
  const teamId = slot === 'home' ? game.data.homeTeamId : game.data.awayTeamId;
  return globalTeams.find((team) => team.id === teamId)?.label ?? '';
}

/** Team-selection modal title (official vs team). */
export function teamSelectionTitle(ctx: TeamSelectionContext | null, t: import('i18next').TFunction): string {
  return ctx?.side === 'official' ? t('ui:title.selectOfficial') : t('ui:title.selectTeam');
}

/** Team-selection modal mode (multi-select group vs single). */
export function teamSelectionMode(ctx: TeamSelectionContext | null): 'group' | 'single' {
  return ctx?.side === 'group' ? 'group' : 'single';
}

/** Preselected teams for the group-selection modal. */
export function teamSelectionPreselected(
  ctx: TeamSelectionContext | null,
  globalTeams: GlobalTeam[]
): GlobalTeam[] {
  return ctx?.side === 'group' ? globalTeams.filter((team) => team.groupId === ctx.slotId) : [];
}

/** Resolve the stored Gameinfo row for a canvas game node.
 *
 * Published non-Swiss games carry ``designer_node_id``. Swiss rows generated
 * before that link existed are matched by their unique standing label.
 */
export function resolveGameInfoId(
  node: GameNode,
  games: GameResultsDisplay[]
): number | null {
  const linked = games.find((game) => game.designer_node_id === node.id);
  if (linked) return linked.id;
  if (!node.id.startsWith('swiss-')) return null;
  const legacySwiss = games.find(
    (game) => game.stage === 'Swiss' && game.standing === node.data.standing
  );
  return legacySwiss ? legacySwiss.id : null;
}
