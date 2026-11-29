import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { fetchJourneys, recordEvent } from '../utils/api';

let fetchMock: ReturnType<typeof vi.fn>;
let originalFetch: typeof fetch;

function response(body: unknown, status = 200) {
  return {
    ok: status < 400,
    status,
    statusText: status < 400 ? 'OK' : 'Error',
    headers: new Headers(),
    json: async () => body,
  } as unknown as Response;
}

beforeEach(() => {
  originalFetch = window.fetch;
  fetchMock = vi.fn(async () => response({ results: [] }));
  window.fetch = fetchMock as unknown as typeof fetch;
});

afterEach(() => {
  vi.unstubAllGlobals();
  window.fetch = originalFetch;
});

describe('Layer 10 shared-client branches retained after legacy deletion', () => {
  it('maps an HTTP failure to a plain Error', async () => {
    fetchMock.mockResolvedValueOnce(response({}, 500));
    let thrown: unknown;
    try {
      await fetchJourneys();
    } catch (error) {
      thrown = error;
    }
    expect((thrown as Error).name).toBe('Error');
    expect((thrown as Error).message).toBe('Failed to fetch journeys: Error');
    expect((thrown as Error & { status?: number }).status).toBeUndefined();
  });

  it('propagates a non-HTTP parse error unchanged', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response('not-json', { status: 200 }) as unknown as Response
    );
    await expect(fetchJourneys()).rejects.toThrow(SyntaxError);
  });

  it('uses a bare array response as-is and an empty array when results are absent', async () => {
    const events = [{ id: 7, event_name: 'gameday_published' }];
    fetchMock.mockResolvedValueOnce(response(events));
    expect(await fetchJourneys()).toEqual(events);
    fetchMock.mockResolvedValueOnce(response({ foo: [] }));
    expect(await fetchJourneys()).toEqual([]);
  });

  it('defaults recordEvent metadata to an empty object', async () => {
    fetchMock.mockResolvedValueOnce(response({ id: 1 }));
    await recordEvent('gameday_created');
    const [, init] = fetchMock.mock.calls[0];
    expect(JSON.parse(String(init.body))).toEqual({
      event_name: 'gameday_created',
      metadata: {},
    });
  });
});
