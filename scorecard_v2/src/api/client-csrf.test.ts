import { afterEach, describe, expect, it, vi } from 'vitest';

import { apiPost } from './client';

let fetchMock: ReturnType<typeof vi.fn>;

function setCookie(value: string) {
  Object.defineProperty(document, 'cookie', {
    configurable: true,
    value: `csrftoken=${value}`,
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('Layer 9 CSRF cookie contract', () => {
  it('omits X-CSRFToken for an empty cookie, like the legacy client', async () => {
    setCookie('');
    fetchMock = vi.fn(async () => ({
      ok: true,
      status: 204,
      statusText: 'No Content',
      headers: new Headers(),
      text: async () => '',
    }));
    vi.stubGlobal('fetch', fetchMock);

    await apiPost('/api/game/', { a: 1 });

    expect(fetchMock.mock.calls[0][1].headers['X-CSRFToken']).toBeUndefined();
  });

  it('sends X-CSRFToken for a non-empty cookie', async () => {
    setCookie('abc123');
    fetchMock = vi.fn(async () => ({
      ok: true,
      status: 204,
      statusText: 'No Content',
      headers: new Headers(),
      text: async () => '',
    }));
    vi.stubGlobal('fetch', fetchMock);

    await apiPost('/api/game/', { a: 1 });

    expect(fetchMock.mock.calls[0][1].headers['X-CSRFToken']).toBe('abc123');
  });
});
