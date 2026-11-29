import { afterEach, describe, expect, it, vi } from 'vitest';

import { apiGet } from '../api';

let fetchMock;

function response(body) {
  return {
    ok: true,
    status: 200,
    statusText: 'OK',
    headers: new Headers(),
    json: async () => body,
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('Layer 7 anonymous polling client', () => {
  it('dispatches the payload and never sends an Authorization header', async () => {
    fetchMock = vi.fn(async () => response({ games: [] }));
    vi.stubGlobal('fetch', fetchMock);
    const dispatch = vi.fn();
    await apiGet('/api/liveticker/games/', 'GAMES')(dispatch);

    expect(dispatch).toHaveBeenCalledWith({
      type: 'GAMES',
      payload: { games: [] },
    });
    expect(fetchMock.mock.calls[0][0]).toBe('/api/liveticker/games/');
    expect(fetchMock.mock.calls[0][1].headers).toEqual({
      Accept: 'application/json, text/plain, */*',
    });
    expect(fetchMock.mock.calls[0][1].credentials).toBeUndefined();
  });

  it('logs and swallows a failed request without dispatching', async () => {
    const error = new Error('offline');
    vi.stubGlobal('fetch', vi.fn(async () => {
      throw error;
    }));
    const log = vi.spyOn(console, 'error').mockImplementation(() => {});
    const dispatch = vi.fn();
    await apiGet('/api/liveticker/games/', 'GAMES')(dispatch);

    expect(dispatch).not.toHaveBeenCalled();
    expect(log).toHaveBeenCalledWith('ups ...', expect.any(Error));
  });


  it('logs and swallows the legacy back error too', async () => {
    axios.defaults.adapter = async () => {
      throw new Error('legacy-offline');
    };
    const log = vi.spyOn(console, 'error').mockImplementation(() => {});
    const dispatch = vi.fn();
    await legacyApiGet('/api/liveticker/games/', 'GAMES')(dispatch);

    expect(dispatch).not.toHaveBeenCalled();
    expect(log).toHaveBeenCalledWith('ups ...', expect.any(Error));
    delete axios.defaults.adapter;
  });

  it('logs the shared error object without dispatching on a non-2xx response', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({
      ok: false,
      status: 500,
      statusText: 'Server Error',
      headers: new Headers(),
      json: async () => ({}),
    })));
    const log = vi.spyOn(console, 'error').mockImplementation(() => {});
    const dispatch = vi.fn();
    await apiGet('/api/liveticker/games/', 'GAMES')(dispatch);
    expect(dispatch).not.toHaveBeenCalled();
    expect(log).toHaveBeenCalledWith('ups ...', expect.objectContaining({
      name: 'LsApiError',
      message: 'HTTP 500',
    }));
  });
});
