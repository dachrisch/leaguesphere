/**
 * Layer 7 migration of the anonymous polling client onto packages/ls-client.
 * No Authorization header is ever sent (the ref never sends one); the Redux
 * thunk shape and the log-and-swallow error policy stay in the app.
 */
import { createClient } from 'ls-client';

export const apiGet = (url, successType) => async (dispatch) => {
  try {
    // axios' default Accept header on the polling path; explicit so the ETag/
    // Vary cache behaviour of the ref bundle is preserved.
    const data = await createClient({
      headers: { Accept: 'application/json, text/plain, */*' },
    }).request('GET', url);
    dispatch({
      type: successType,
      payload: data,
    });
  } catch (err) {
    console.error('ups ...', err);
  }
};
