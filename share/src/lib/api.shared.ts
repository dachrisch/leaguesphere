/**
 * Layer 3 migration of the public widget client onto packages/ls-client.
 * `api.ts` is the one-line switch; the pre-move client is kept verbatim in
 * `api.legacy.ts` so flipping that line is a real rollback.
 */
import { createClient, LsApiError, snapshotUrl } from 'ls-client';
import type { Fetcher, SnapshotFilters } from 'ls-client';

import type { Snapshot, TeamDirectoryEntry } from './types';

export type { Fetcher, SnapshotFilters, SnapshotInclude } from 'ls-client';
export { snapshotUrl } from 'ls-client';
export { parseRetryAfter } from 'ls-client';

export const RETRY_AFTER_CAP_SECONDS = 30;
const RETRY_AFTER_DEFAULT_SECONDS = 1;

/** App adapter: the widget's observable error shape is unchanged until Layer 10. */
export class HttpError extends Error {
  readonly status: number;
  readonly retryAfterSeconds: number | null;

  constructor(status: number, retryAfterSeconds: number | null = null) {
    super(`HTTP ${status}`);
    this.name = 'HttpError';
    this.status = status;
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

export function retryDelayMs(error: unknown): number | null {
  if (!(error instanceof HttpError) || error.status !== 429) {
    return null;
  }
  const seconds = Math.min(
    error.retryAfterSeconds ?? RETRY_AFTER_DEFAULT_SECONDS,
    RETRY_AFTER_CAP_SECONDS
  );
  return seconds * 1000;
}

async function getJson<T>(
  url: string,
  fetcher: Fetcher,
  cache?: RequestCache
): Promise<T> {
  const client = createClient({
    fetcher,
    headers: { Accept: 'application/json' },
    // Legacy called response.json() directly: a malformed body rejects.
    strictJson: true,
  });
  try {
    return await client.request<T>(
      'GET',
      url,
      cache === undefined ? {} : { cache }
    );
  } catch (error) {
    throw toLegacyError(error);
  }
}

/**
 * App error shim: malformed bodies keep their SyntaxError; a wrapped fetch
 * rejection becomes a plain Error (legacy never returned an LsApiError); real
 * HTTP errors keep the widget's HttpError shape. No ES2022 ErrorOptions.
 */
function toLegacyError(error: unknown): unknown {
  if (!(error instanceof LsApiError)) {
    return error;
  }
  if (error.status === 0) {
    return new Error(error.message);
  }
  return new HttpError(error.status, error.retryAfterSeconds);
}

export const SNAPSHOT_SCHEMA_VERSION = 1;

export function assertSnapshotVersion(snapshot: Snapshot): void {
  if (
    snapshot.schema_version !== undefined &&
    snapshot.schema_version !== SNAPSHOT_SCHEMA_VERSION
  ) {
    throw new HttpError(502, null);
  }
}

export function fetchSnapshot(
  teamIds: number[],
  filtersOrFetcher: SnapshotFilters | Fetcher = {},
  maybeFetcher: Fetcher = fetch
): Promise<Snapshot> {
  const filters =
    typeof filtersOrFetcher === 'function' ? {} : filtersOrFetcher;
  const fetcher =
    typeof filtersOrFetcher === 'function' ? filtersOrFetcher : maybeFetcher;
  return getJson<Snapshot>(snapshotUrl(teamIds, filters), fetcher, 'no-cache').then(
    (snapshot) => {
      assertSnapshotVersion(snapshot);
      return snapshot;
    }
  );
}

export function seasonsUrl(): string {
  return '/api/seasons/';
}

export function fetchSeasons(
  fetcher: Fetcher = fetch
): Promise<{ id: number; name: string }[]> {
  return getJson('/api/seasons/', fetcher);
}

export function teamsUrl(search: string): string {
  const params = new URLSearchParams({ search, page_size: '50' });
  return `/api/teams/?${params.toString()}`;
}

export async function fetchTeams(
  search: string,
  fetcher: Fetcher = fetch
): Promise<TeamDirectoryEntry[]> {
  const data = await getJson<{ results: TeamDirectoryEntry[] }>(
    teamsUrl(search),
    fetcher
  );
  return data.results;
}
