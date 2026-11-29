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

describe('shared-back error shim branches', () => {
  it('converts a wrapped fetch rejection (status 0) to a plain Error', async () => {
    const fetcher = async () => {
      throw new Error('offline');
    };
    let thrown: unknown;
    try {
      await active.fetchSnapshot([159], fetcher);
    } catch (error) {
      thrown = error;
    }
    expect(thrown).toBeInstanceOf(Error);
    expect((thrown as Error).name).toBe('Error');
    expect((thrown as Error).message).toBe('offline');
  });

  it('forwards a Retry-After value into the app HttpError', async () => {
    const fetcher = async () =>
      new Response('{}', {
        status: 429,
        headers: { 'Retry-After': '9', 'Content-Type': 'application/json' },
      });
    let thrown: unknown;
    try {
      await active.fetchSnapshot([159], fetcher);
    } catch (error) {
      thrown = error;
    }
    const httpError = thrown as active.HttpError;
    expect(httpError.status).toBe(429);
    expect(httpError.retryAfterSeconds).toBe(9);
  });
});

describe('snapshot schema version gate', () => {
  it('accepts a snapshot with no schema_version field', () => {
    expect(() => active.assertSnapshotVersion({} as never)).not.toThrow();
  });

  it('accepts the supported schema version', () => {
    expect(() =>
      active.assertSnapshotVersion({ schema_version: 1 } as never)
    ).not.toThrow();
  });

  it('rejects an unsupported schema version with HttpError 502', () => {
    let thrown: unknown;
    try {
      active.assertSnapshotVersion({ schema_version: 2 } as never);
    } catch (error) {
      thrown = error;
    }
    const httpError = thrown as active.HttpError;
    expect(httpError.name).toBe('HttpError');
    expect(httpError.status).toBe(502);
    expect(httpError.retryAfterSeconds).toBeNull();
  });
});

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

  it('propagates a rejected fetch with identical class, name, message and status', async () => {
    const sharedFetcher = vi.fn(async () => {
      throw new Error('network down');
    });
    const legacyFetcher = vi.fn(async () => {
      throw new Error('network down');
    });
    const caught = async (run: () => Promise<unknown>): Promise<Error> => {
      try {
        await run();
      } catch (error) {
        return error as Error;
      }
      throw new Error('expected a rejection');
    };
    const a = await caught(() => active.fetchSeasons(sharedFetcher));
    const b = await caught(() => legacy.fetchSeasons(legacyFetcher));
    expect(a).toBeInstanceOf(Error);
    expect(b).toBeInstanceOf(Error);
    expect(a.name).toBe('Error');
    expect(b.name).toBe('Error');
    expect(a.message).toBe(b.message);
    expect((a as Error & { status?: number }).status).toBeUndefined();
    expect((b as Error & { status?: number }).status).toBeUndefined();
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
