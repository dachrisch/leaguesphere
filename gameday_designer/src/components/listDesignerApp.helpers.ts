/**
 * Pure helpers for ListDesignerApp (extracted so the component file stays within
 * the source-size budget). Behavior is identical to the previous inline code.
 */

import type { GameNode, GlobalTeam } from '../types/flowchart';

export type TeamSelectionContext = {
  slotId: string;
  side: 'home' | 'away' | 'official' | 'group' | 'replace';
};

/** Published/locked gamedays disable structural edits (anything not DRAFT). */
export function computeIsLocked(metadata: { status?: string } | null | undefined): boolean {
  return metadata?.status ? metadata.status !== 'DRAFT' : false;
}

/** Tour A auto-runs only when it is loaded, unseen, a gameday id exists and it has not started. */
export function computeShouldRunTourA(
  tourALoading: boolean,
  tourASeen: boolean,
  id: string | undefined,
  tourAStarted: boolean
) {
  return !tourALoading && !tourASeen && id && !tourAStarted;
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