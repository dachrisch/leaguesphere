import { describe, expect, it, vi } from 'vitest';

import * as active from '../lib/api';
import * as legacy from '../lib/api.legacy';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

/** The same request, run through both backs, must produce the identical init. */
async function signature<T>(
  shared: (fetcher: active.Fetcher) => Promise<T>,
  old: (fetcher: legacy.Fetcher) => Promise<T>
) {
  const sharedFetcher = vi.fn(async () => jsonResponse({ results: [], gamedays: [] }));
  const legacyFetcher = vi.fn(async () => jsonResponse({ results: [], gamedays: [] }));
  await shared(sharedFetcher);
  await old(legacyFetcher);
  expect(sharedFetcher.mock.calls).toEqual(legacyFetcher.mock.calls);
}

describe('Layer 3 one-line switch equivalence', () => {
  it('builds identical urls on both backs', () => {
    const filters = { include: ['games', 'live'] as const, season: 5, year: '2026' };
    expect(active.snapshotUrl([159, 287], filters)).toBe(
      legacy.snapshotUrl([159, 287], filters)
    );
    expect(active.seasonsUrl()).toBe(legacy.seasonsUrl());
    expect(active.teamsUrl('Renegades')).toBe(legacy.teamsUrl('Renegades'));
  });

  it('keeps the HttpError shape and retry matrix', () => {
    for (const seconds of [null, 0, 2, 31]) {
      const a = new active.HttpError(429, seconds);
      const b = new legacy.HttpError(429, seconds);
      expect({ ...a, message: a.message }).toEqual({ ...b, message: b.message });
      expect(active.retryDelayMs(a)).toBe(legacy.retryDelayMs(b));
    }
    expect(active.retryDelayMs(new Error('nope'))).toBeNull();
  });

  it('propagates a rejected fetch with the same message on both backs', async () => {
    const sharedFetcher = vi.fn(async () => {
      throw new Error('network down');
    });
    const legacyFetcher = vi.fn(async () => {
      throw new Error('network down');
    });
    await expect(active.fetchSeasons(sharedFetcher)).rejects.toThrow('network down');
    await expect(legacy.fetchSeasons(legacyFetcher)).rejects.toThrow('network down');
  });

  it('rejects a malformed 200 body identically on both backs', async () => {
    const sharedFetcher = vi.fn(async () => new Response('not-json', { status: 200 }));
    const legacyFetcher = vi.fn(async () => new Response('not-json', { status: 200 }));
    await expect(active.fetchSeasons(sharedFetcher)).rejects.toThrow(SyntaxError);
    await expect(legacy.fetchSeasons(legacyFetcher)).rejects.toThrow(SyntaxError);
  });

  it('sends byte-identical fetcher calls for all three read paths', async () => {
    await signature(
      (fetcher) => active.fetchSnapshot([159], fetcher),
      (fetcher) => legacy.fetchSnapshot([159], fetcher)
    );
    await signature(
      (fetcher) => active.fetchSeasons(fetcher),
      (fetcher) => legacy.fetchSeasons(fetcher)
    );
    await signature(
      (fetcher) => active.fetchTeams('A', fetcher),
      (fetcher) => legacy.fetchTeams('A', fetcher)
    );
  });
});
