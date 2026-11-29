/**
 * Layer 8 migration of the scorecard v1 Redux write client onto ls-client.
 * Thunks stay in the app; only the HTTP call and its error translation move.
 * The pre-move client is verbatim in api.legacy.js (one-line rollback).
 */
import { createClient, LsApiError } from 'ls-client';
import { returnErrors } from '../messages';

function getCookie(name) {
  const prefix = `${name}=`;
  for (const part of document.cookie.split(';')) {
    const trimmed = part.trim();
    if (trimmed.startsWith(prefix)) {
      return decodeURIComponent(trimmed.slice(prefix.length));
    }
  }
  return null;
}

function client(getState) {
  const token = getState().authReducer.token;
  const headers = { 'Content-Type': 'application/json' };
  if (token) {
    headers.Authorization = `Token ${token}`;
  }
  return createClient({
    headers,
    // The legacy back mutated axios.defaults XSRF names at import; inject the
    // same names per client instead.
    csrf: {
      cookieName: 'csrftoken',
      headerName: 'X-CSRFToken',
      getCookie,
    },
  });
}

function dispatchFailure(dispatch, err, errorType, useOptional) {
  const isApiError = err instanceof LsApiError;
  const data = isApiError ? err.body : undefined;
  const status = isApiError ? err.status : undefined;
  dispatch(returnErrors(data, status));
  if (!useOptional || errorType) {
    dispatch({
      type: errorType,
      payload: data || (isApiError ? err.message : undefined),
    });
  }
}

async function send(dispatch, getState, method, url, body, successType, errorType) {
  try {
    const data = await client(getState).request(method, url, { body });
    dispatch({ type: successType, payload: data });
  } catch (err) {
    dispatchFailure(dispatch, err, errorType, false);
  }
}

export const apiPost = (url, body, successType, errorType) => async (
  dispatch,
  getState
) => send(dispatch, getState, 'POST', url, body, successType, errorType);

export const apiDelete = (url, body, successType, errorType) => async (
  dispatch,
  getState
) => {
  // Legacy put the body in the axios config (`{...header, data: body}`), not
  // in the fetch init; the package client serialises it as a normal body.
  try {
    const data = await client(getState).request('DELETE', url, { body });
    dispatch({ type: successType, payload: data });
  } catch (err) {
    dispatchFailure(dispatch, err, errorType, false);
  }
};

export const apiPut = (url, body, successType, errorType) => async (
  dispatch,
  getState
) => send(dispatch, getState, 'PUT', url, body, successType, errorType);

export const apiGet = (url, successType, errorType) => async (
  dispatch,
  getState
) => {
  try {
    const data = await client(getState).request('GET', url);
    if (data) {
      dispatch({ type: successType, payload: data });
    }
  } catch (err) {
    dispatchFailure(dispatch, err, errorType, true);
  }
};
