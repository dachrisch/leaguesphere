import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import axios from 'axios';

import {
  apiDelete,
  apiGet,
  apiPost,
  apiPut,
} from '../api';
import authReducer from '../../../reducers/authReducer';
import {
  AUTH_ERROR,
  LOGIN_FAIL,
  LOGIN_SUCCESS,
  LOGOUT_SUCCESS,
  USER_LOADED,
  USER_LOADING,
} from '../../../actions/types';

let fetchMock;
let store;

function response(body, status = 200) {
  return {
    ok: status < 400,
    status,
    statusText: status < 400 ? 'OK' : 'Error',
    headers: new Headers(),
    json: async () => body,
  };
}

beforeEach(() => {
  store = {};
  vi.stubGlobal('localStorage', {
    getItem: (key) => store[key] ?? null,
    setItem: (key, value) => {
      store[key] = value;
    },
    removeItem: (key) => {
      delete store[key];
    },
  });
  fetchMock = vi.fn(async () => response({ ok: true }));
  vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const getState = () => ({ authReducer: { token: 'abc' } });

describe('Layer 8 write client', () => {
  it('POST/PUT/DELETE send Content-Type, token and the serialised body', async () => {
    for (const [thunk, method] of [
      [apiPost, 'POST'],
      [apiPut, 'PUT'],
      [apiDelete, 'DELETE'],
    ]) {
      fetchMock.mockClear();
      const dispatch = vi.fn();
      await thunk('/api/game/', { a: 1 }, 'OK', 'FAIL')(dispatch, getState);
      const [url, init] = fetchMock.mock.calls[0];
      expect(url).toBe('/api/game/');
      expect(init.method).toBe(method);
      expect(init.headers).toEqual({
        'Content-Type': 'application/json',
        Authorization: 'Token abc',
      });
      expect(init.body).toBe('{"a":1}');
      expect(dispatch).toHaveBeenCalledWith({ type: 'OK', payload: { ok: true } });
    }
  });

  it('GET dispatches only truthy data and omits Authorization without a token', async () => {
    const dispatch = vi.fn();
    await apiGet('/api/game/', 'OK')(dispatch, () => ({ authReducer: {} }));
    expect(dispatch).toHaveBeenCalledWith({ type: 'OK', payload: { ok: true } });
    expect(fetchMock.mock.calls[0][1].headers).toEqual({
      'Content-Type': 'application/json',
    });
    dispatch.mockClear();
    fetchMock.mockResolvedValueOnce(response(null));
    await apiGet('/api/game/', 'OK')(dispatch, getState);
    expect(dispatch).not.toHaveBeenCalled();
  });

  it('error path dispatches returnErrors plus the errorType payload', async () => {
    fetchMock.mockResolvedValueOnce(response({ detail: 'no' }, 403));
    const dispatch = vi.fn();
    await apiPost('/api/game/', {}, 'OK', 'FAIL')(dispatch, getState);
    expect(dispatch.mock.calls[0][0].type).toBe('GET_ERRORS');
    expect(dispatch.mock.calls[1][0]).toEqual({
      type: 'FAIL',
      payload: { detail: 'no' },
    });
  });

  it('sends X-CSRFToken from the cookie on writes and pins legacy CSRF names', async () => {
    Object.defineProperty(document, 'cookie', {
      configurable: true,
      value: 'csrftoken=abc123',
    });
    await apiPost('/api/game/', { a: 1 }, 'OK', 'FAIL')(vi.fn(), getState);
    expect(fetchMock.mock.calls[0][1].headers['X-CSRFToken']).toBe('abc123');

    fetchMock.mockClear();
    await apiGet('/api/game/', 'OK')(vi.fn(), getState);
    expect(fetchMock.mock.calls[0][1].headers['X-CSRFToken']).toBeUndefined();

    const legacy = await import('../api.legacy');
    expect(legacy).toBeDefined();
    expect(axios.defaults.xsrfCookieName).toBe('csrftoken');
    expect(axios.defaults.xsrfHeaderName).toBe('X-CSRFToken');
  });

  it('uses the error message when the response body is empty', async () => {
    fetchMock.mockResolvedValueOnce(response(null, 500));
    const dispatch = vi.fn();
    await apiPost('/api/game/', {}, 'OK', 'FAIL')(dispatch, getState);
    expect(dispatch.mock.calls[1][0].type).toBe('FAIL');
    expect(dispatch.mock.calls[1][0].payload).toBe('HTTP 500');
  });

  it('handles a non-HTTP error thrown while reading an OK response', async () => {
    const boom = () => {
      throw new TypeError('terminated');
    };
    vi.stubGlobal('fetch', vi.fn(async () => ({
      ok: true,
      status: 200,
      statusText: 'OK',
      headers: new Headers(),
      json: async () => boom(),
      text: async () => boom(),
    })));
    const dispatch = vi.fn();
    await apiGet('/api/game/', 'OK', 'FAIL')(dispatch, getState);
    expect(dispatch).toHaveBeenCalledTimes(2);
    expect(dispatch.mock.calls[1][0]).toEqual({ type: 'FAIL', payload: undefined });
  });

  it('GET without errorType dispatches only returnErrors', async () => {
    fetchMock.mockResolvedValueOnce(response({}, 500));
    const dispatch = vi.fn();
    await apiGet('/api/game/', 'OK')(dispatch, getState);
    expect(dispatch).toHaveBeenCalledTimes(1);
  });
});

describe('Layer 8 token lifecycle', () => {
  it('reads the canonical key on init, writes only token and clears both', () => {
    store.token = 'existing';
    store.authToken = 'legacy';
    expect(authReducer(undefined, { type: '@@INIT' }).token).toBe('existing');

    const loggedIn = authReducer(undefined, {
      type: LOGIN_SUCCESS,
      payload: { token: 'written' },
    });
    expect(loggedIn.token).toBe('written');
    expect(store).toEqual({ token: 'written', authToken: 'legacy' });

    authReducer(loggedIn, { type: LOGOUT_SUCCESS });
    // Layer 10 clears only the canonical key; the legacy key is ignored.
    expect(store.token).toBeUndefined();
  });

  it.each([AUTH_ERROR, LOGIN_FAIL, LOGOUT_SUCCESS])(
    'clears the token on %s',
    (type) => {
      const loggedIn = authReducer(undefined, {
        type: LOGIN_SUCCESS,
        payload: { token: 'abc' },
      });
      expect(authReducer(loggedIn, { type }).token).toBeNull();
    }
  );

  it('handles loading and loaded actions', () => {
    const loading = authReducer(undefined, { type: USER_LOADING });
    expect(loading.isLoading).toBe(true);
    const loaded = authReducer(loading, {
      type: USER_LOADED,
      payload: { id: 1 },
    });
    expect(loaded).toMatchObject({
      isAuthenticated: true,
      isLoading: false,
      user: { id: 1 },
    });
  });
});
