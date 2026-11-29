import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { clearToken, readToken, writeToken } from 'ls-client';
import * as active from '../utils/api';
import * as legacy from '../utils/api.legacy';

let store: Record<string, string>;
let fetchMock: ReturnType<typeof vi.fn>;
let originalFetch: typeof fetch;

function response(body: unknown, status = 200) {
  return {
    ok: status < 400,
    status,
    statusText: status < 400 ? 'OK' : 'Error',
    json: async () => body,
  } as unknown as Response;
}

beforeEach(() => {
  store = {};
  vi.stubGlobal('localStorage', {
    getItem: (key: string) => store[key] ?? null,
    setItem: (key: string, value: string) => {
      store[key] = value;
    },
    removeItem: (key: string) => {
      delete store[key];
    },
    clear: () => {
      store = {};
    },
  });
  originalFetch = window.fetch;
  fetchMock = vi.fn(async () => response({ results: [] }));
  window.fetch = fetchMock as unknown as typeof fetch;
});

afterEach(() => {
  vi.unstubAllGlobals();
  window.fetch = originalFetch;
  vi.clearAllMocks();
});

describe('Layer 4 dual-read matrix', () => {
  it('uses the canonical token key', async () => {
    store.token = 'canonical';
    expect(readToken()).toBe('canonical');
    await active.fetchJourneys();
    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe('Token canonical');
  });

  it('falls back to the legacy authToken key, matching the old client', async () => {
    store.authToken = 'legacy';
    expect(readToken()).toBe('legacy');
    await active.fetchJourneys();
    await legacy.fetchJourneys();
    const [a, b] = fetchMock.mock.calls;
    expect(a[1].headers.Authorization).toBe('Token legacy');
    expect(a[1].headers.Authorization).toBe(b[1].headers.Authorization);
  });

  it('prefers token when both keys are set', () => {
    store.token = 'canonical';
    store.authToken = 'legacy';
    expect(readToken()).toBe('canonical');
  });

  it('sends no Authorization header when no token is present', async () => {
    await active.fetchJourneys();
    await legacy.fetchJourneys();
    const [a, b] = fetchMock.mock.calls;
    expect(a[1].headers.Authorization).toBeUndefined();
    expect(a[1].headers.Authorization).toBe(b[1].headers.Authorization);
    await expect(active.getGamedayEvents('u1')).rejects.toThrow(
      'No authentication token found'
    );
  });

  it('writes only token and clears both keys', () => {
    writeToken('written');
    expect(store).toEqual({ token: 'written' });
    store.authToken = 'legacy';
    clearToken();
    expect(store).toEqual({});
  });

  it('keeps the plain Error class and message on a non-OK response', async () => {
    const failed = () => ({ ok: false, status: 500, statusText: 'Server Error' } as unknown as Response);
    fetchMock.mockResolvedValueOnce(failed());
    fetchMock.mockResolvedValueOnce(failed());
    const caught = async (run: () => Promise<unknown>): Promise<Error> => {
      try {
        await run();
      } catch (error) {
        return error as Error;
      }
      throw new Error('expected a rejection');
    };
    const a = await caught(() => active.fetchJourneys());
    const b = await caught(() => legacy.fetchJourneys());
    expect(a.name).toBe('Error');
    expect(b.name).toBe('Error');
    expect(a.message).toBe(b.message);
    expect((a as Error & { status?: number }).status).toBeUndefined();
    expect((b as Error & { status?: number }).status).toBeUndefined();
  });

  it('keeps identical request signatures on both backs', async () => {
    store.authToken = 'legacy';
    await active.fetchJourneys(7);
    await legacy.fetchJourneys(7);
    const [a, b] = fetchMock.mock.calls;
    expect(a[0]).toBe(b[0]);
    expect(a[1]).toEqual(b[1]);
  });
});

/**
 * Full dual-back matrix. Every journey client function is exercised through
 * both the shared back and the retained legacy back, with identical inputs,
 * so the migration's patch coverage pins every branch of both implementations.
 */
type JourneyApi = Pick<
  typeof active,
  | 'fetchJourneys'
  | 'fetchEvents'
  | 'fetchJourneySessions'
  | 'fetchGlobalAdoption'
  | 'recordEvent'
  | 'getGamedayEvents'
  | 'fetchGameCreationStats'
>;

type Invocation = {
  name: string;
  run: (api: JourneyApi) => Promise<unknown>;
};

const invocations: Invocation[] = [
  { name: 'fetchJourneys (filtered)', run: (api) => api.fetchJourneys(7) },
  { name: 'fetchJourneys (all)', run: (api) => api.fetchJourneys() },
  { name: 'fetchEvents (filtered)', run: (api) => api.fetchEvents(3) },
  { name: 'fetchEvents (all)', run: (api) => api.fetchEvents() },
  { name: 'fetchJourneySessions (default)', run: (api) => api.fetchJourneySessions() },
  { name: 'fetchJourneySessions (days)', run: (api) => api.fetchJourneySessions(14) },
  { name: 'fetchGlobalAdoption', run: (api) => api.fetchGlobalAdoption() },
  {
    name: 'recordEvent (with metadata)',
    run: (api) => api.recordEvent('gameday_created', { gameday_id: 123 }),
  },
  { name: 'recordEvent (no metadata)', run: (api) => api.recordEvent('gameday_created') },
  { name: 'getGamedayEvents (success + filter)', run: (api) => api.getGamedayEvents('u1') },
  { name: 'fetchGameCreationStats (default)', run: (api) => api.fetchGameCreationStats() },
  {
    name: 'fetchGameCreationStats (days)',
    run: (api) => api.fetchGameCreationStats('14'),
  },
];

async function caughtError(run: () => Promise<unknown>): Promise<Error> {
  try {
    await run();
  } catch (error) {
    return error as Error;
  }
  throw new Error('expected a rejection');
}

describe('shared-back error and flatten fallbacks', () => {
  it('propagates a non-HTTP parse error unchanged', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response('not-json', { status: 200 }) as unknown as Response
    );
    await expect(active.fetchJourneys()).rejects.toThrow(SyntaxError);
  });

  it('uses an empty array when a paginated response has no results key', async () => {
    fetchMock.mockResolvedValueOnce(response({ foo: [] }));
    expect(await active.fetchJourneys()).toEqual([]);
  });

  it('uses a bare array response as-is', async () => {
    const events = [{ id: 7, event_name: 'gameday_published' }];
    fetchMock.mockResolvedValueOnce(response(events));
    expect(await active.fetchJourneys()).toEqual(events);
  });
});

describe('Layer 4 full dual-back matrix', () => {
  beforeEach(() => {
    // The legacy back reads only `authToken`; the active back prefers `token`.
    // Setting both to the same value keeps the dual-back comparison exact.
    store.token = 'canonical';
    store.authToken = 'canonical';
    // A gameday event plus a non-matching event pins the filter in
    // getGamedayEvents on both backs.
    fetchMock.mockImplementation(async () =>
      response({
        results: [
          { id: 1, event_name: 'gameday_published' },
          { id: 2, event_name: 'template_applied' },
          { id: 3, event_name: 'unrelated' },
        ],
      })
    );
  });

  it.each(invocations)('$name sends an identical request on both backs', async ({ run }) => {
    await run(active);
    const sharedCall = fetchMock.mock.calls[0];
    fetchMock.mockClear();
    await run(legacy);
    const legacyCall = fetchMock.mock.calls[0];

    expect(legacyCall[0]).toBe(sharedCall[0]);
    expect(legacyCall[1]).toEqual(sharedCall[1]);
    expect(sharedCall[1].headers.Authorization).toBe('Token canonical');
    expect(sharedCall[1].credentials).toBe('include');
  });

  it.each(invocations)('$name rejects with the same plain Error on both backs', async ({ run }) => {
    fetchMock.mockResolvedValueOnce(
      response({ detail: 'server error' }, 500)
    );
    const sharedError = await caughtError(() => run(active));
    fetchMock.mockResolvedValueOnce(
      response({ detail: 'server error' }, 500)
    );
    const legacyError = await caughtError(() => run(legacy));

    expect(sharedError.name).toBe('Error');
    expect(legacyError.name).toBe('Error');
    expect(sharedError.message).toBe(legacyError.message);
    expect((sharedError as Error & { status?: number }).status).toBeUndefined();
    expect((legacyError as Error & { status?: number }).status).toBeUndefined();
  });
});
