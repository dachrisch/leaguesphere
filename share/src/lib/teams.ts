import { getI18n } from 'react-i18next';

import type { ApiGameResult, Snapshot, SnapshotTeam } from './types';

function teamEntry(snapshot: Snapshot, teamId: number | null): SnapshotTeam | null {
  if (teamId === null) {
    return null;
  }
  return snapshot.teams?.[String(teamId)] ?? null;
}

const CATEGORY_FALLBACK: Record<string, string> = {
  adults: 'Erwachsene',
  women: 'Damen',
  u11: 'U11',
  u13: 'U13',
  u15: 'U15',
  u17: 'U17',
  u19: 'U19',
};

function categoryLabel(category: string | undefined): string {
  if (!category) {
    return '';
  }
  const fallback = CATEGORY_FALLBACK[category] ?? '';
  const i18n = getI18n();
  if (!i18n) return fallback; // pragma: no branch -- i18n is initialized before any render
  return i18n.t(`ui:category.${category}`, { defaultValue: fallback });
}

function appendBadge(base: string, badge: string): string {
  if (!badge || base.toLocaleLowerCase().endsWith(badge.toLocaleLowerCase())) {
    return base;
  }
  return `${base} ${badge}`;
}

/**
 * Fan-facing team name from the snapshot's resolved display fields
 * (`display_name` + optional badge/suffix, #3267), falling back to the full
 * description, then the result's short code or placeholder label.
 */
export function teamDisplayName(
  snapshot: Snapshot,
  result: ApiGameResult | null
): string {
  if (result === null) {
    return '';
  }
  const entry = teamEntry(snapshot, result.team_id);
  if (entry === null || !entry.display_name) {
    return entry?.description || result.team_name;
  }
  let name = appendBadge(entry.display_name, categoryLabel(entry.display_badge));
  if (entry.display_suffix) {
    name = `${name} ${entry.display_suffix}`;
  }
  return name;
}

export function teamLogo(snapshot: Snapshot, teamId: number | null): string | null {
  return teamEntry(snapshot, teamId)?.logo ?? null;
}
