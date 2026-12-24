import { afterEach, describe, expect, it, vi } from 'vitest';

import { fetchNavSearch } from '../api';

const RESPONSE = { query: 'drag', groups: [], total: 0 };

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('fetchNavSearch', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('uses the shared ls-client transport with business GET and q param', async () => {
    const fetchStub = vi.fn().mockResolvedValue(jsonResponse(RESPONSE));
    vi.stubGlobal('fetch', fetchStub);
    const controller = new AbortController();

    const result = await fetchNavSearch('/api/nav/search/', 'drag', {
      signal: controller.signal,
    });

    expect(result).toEqual(RESPONSE);
    expect(fetchStub).toHaveBeenCalledTimes(1);
    const [url, init] = fetchStub.mock.calls[0] as [string, RequestInit];
    expect(url).toBe('/api/nav/search/?q=drag');
    expect(init.method).toBeUndefined();
    expect(init.credentials).toBe('same-origin');
    expect(init.signal).toBe(controller.signal);
    expect((init.headers as Record<string, string>).Accept).toBe(
      'application/json'
    );
  });

  it('accepts an injected fetcher and surfaces HTTP errors via LsApiError', async () => {
    const fetcher = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: 'throttled' }), {
        status: 429,
        headers: { 'Content-Type': 'application/json' },
      })
    );

    await expect(
      fetchNavSearch('/api/nav/search/', '', { fetcher })
    ).rejects.toMatchObject({ status: 429 });
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(fetcher.mock.calls[0][0]).toBe('/api/nav/search/?q=');
  });
});
