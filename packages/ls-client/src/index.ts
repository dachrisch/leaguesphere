/**
 * Shared HTTP client for LeagueSphere frontends.
 *
 * Phase 4 Layer 1 ships the packaging spike: one real helper moved verbatim
 * from `share/src/lib/api.ts`. The typed request core, one error type and the
 * canonical token contract are added in Layer 2.
 */

export type SnapshotInclude = 'games' | 'teams' | 'standings' | 'live';

export interface SnapshotFilters {
  season?: number;
  /** Seasons whose name starts with this year ("2025" → "2025/2026"). */
  year?: string;
  league?: number;
  dateFrom?: string;
  dateTo?: string;
  /** Readonly so the characterisation test's `as const` pins survive the move. */
  include?: readonly SnapshotInclude[];
}

/** /api/snapshot/ is the public widget's only data source. */
export function snapshotUrl(
  teamIds: number[],
  filters: SnapshotFilters = {}
): string {
  const params = new URLSearchParams();
  teamIds.forEach((id) => params.append('team', String(id)));
  params.set('include', (filters.include ?? ['games']).join(','));
  if (filters.season !== undefined) {
    params.set('season', String(filters.season));
  }
  if (filters.year !== undefined) {
    params.set('year', filters.year);
  }
  if (filters.league !== undefined) {
    params.set('league', String(filters.league));
  }
  if (filters.dateFrom !== undefined) {
    params.set('date_from', filters.dateFrom);
  }
  if (filters.dateTo !== undefined) {
    params.set('date_to', filters.dateTo);
  }
  return `/api/snapshot/?${params.toString()}`;
}
