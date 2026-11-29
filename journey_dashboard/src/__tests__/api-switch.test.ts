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
