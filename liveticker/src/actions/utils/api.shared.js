/**
 * Layer 7 migration of the anonymous polling client onto packages/ls-client.
 * No Authorization header is ever sent (the ref never sends one); the Redux
 * thunk shape and the log-and-swallow error policy stay in the app.
 */
import { createClient } from 'ls-client';

export const apiGet = (url, successType) => async (dispatch) => {
  try {
    const data = await createClient().request('GET', url);
    dispatch({
      type: successType,
      payload: data,
    });
  } catch (err) {
    console.error('ups ...', err);
  }
};
