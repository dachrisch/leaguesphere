import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import axios from 'axios';

import { apiDelete, apiGet, apiPost, apiPut } from '../api.legacy';

const getState = (token) => () => ({ authReducer: { token } });
let adapter;

beforeEach(() => {
  adapter = vi.fn(async (config) => ({
    data: { ok: true },
    status: 200,
    statusText: 'OK',
    headers: {},
    config,
  }));
  axios.defaults.adapter = adapter;
});

afterEach(() => {
  delete axios.defaults.adapter;
  vi.restoreAllMocks();
});

describe('Layer 8 retained axios back (dual-back characterization)', () => {
  it.each([
    ['apiPost', apiPost],
    ['apiPut', apiPut],
    ['apiDelete', apiDelete],
  ])('%s dispatches success with a token', async (_name, thunk) => {
    const dispatch = vi.fn();
    await thunk('/api/game/', { a: 1 }, 'OK', 'FAIL')(dispatch, getState('abc'));

    expect(dispatch).toHaveBeenCalledWith({ type: 'OK', payload: { ok: true } });
    expect(adapter.mock.calls[0][0].headers.Authorization).toBe('Token abc');
    expect(adapter.mock.calls[0][0].headers['Content-Type']).toBe(
      'application/json'
    );
  });

  it('omits Authorization without a token', async () => {
    const dispatch = vi.fn();
    await apiPost('/api/game/', {}, 'OK', 'FAIL')(dispatch, getState(undefined));
    expect(adapter.mock.calls[0][0].headers.Authorization).toBeUndefined();
  });

  it.each([
    ['apiPost', apiPost],
    ['apiPut', apiPut],
    ['apiDelete', apiDelete],
  ])('%s dispatches returnErrors and the error type on failure', async (_name, thunk) => {
    const failure = Object.assign(new Error('Request failed'), {
      response: { data: { detail: 'nope' }, status: 403 },
    });
    adapter.mockRejectedValueOnce(failure);
    const dispatch = vi.fn();
    await thunk('/api/game/', {}, 'OK', 'FAIL')(dispatch, getState('abc'));

    expect(dispatch.mock.calls[0][0].type).toBe('GET_ERRORS');
    expect(dispatch.mock.calls[1][0]).toEqual({ type: 'FAIL' });
  });

  it('API GET dispatches only truthy data', async () => {
    const dispatch = vi.fn();
    await apiGet('/api/game/', 'OK')(dispatch, getState('abc'));
    expect(dispatch).toHaveBeenCalledWith({ type: 'OK', payload: { ok: true } });

    dispatch.mockClear();
    adapter.mockResolvedValueOnce({ data: null, status: 200, statusText: 'OK', headers: {}, config: {} });
    await apiGet('/api/game/', 'OK')(dispatch, getState('abc'));
    expect(dispatch).not.toHaveBeenCalled();
  });

  it('API GET handles failure with and without errorType', async () => {
    const failure = Object.assign(new Error('offline'), {
      response: { data: { detail: 'gone' }, status: 404 },
    });
    adapter.mockRejectedValueOnce(failure);
    const dispatch = vi.fn();
    await apiGet('/api/game/', 'OK', 'FAIL')(dispatch, getState('abc'));
    expect(dispatch.mock.calls[1][0]).toEqual({
      type: 'FAIL',
      payload: { detail: 'gone' },
    });

    adapter.mockRejectedValueOnce(failure);
    const second = vi.fn();
    await apiGet('/api/game/', 'OK')(second, getState('abc'));
    expect(second).toHaveBeenCalledTimes(1);
  });

  it('pins the CSRF defaults that the shared back now injects per client', () => {
    expect(axios.defaults.xsrfCookieName).toBe('csrftoken');
    expect(axios.defaults.xsrfHeaderName).toBe('X-CSRFToken');
  });
});
