/**
 * Layer 8: token lifecycle now goes through packages/ls-client.
 * ROLLBACK: replace imports and calls with the verbatim authReducer.legacy.js.
 */
import { clearToken, readToken, writeToken } from 'ls-client';
import {
  USER_LOADED,
  USER_LOADING,
  AUTH_ERROR,
  LOGIN_FAIL,
  LOGIN_SUCCESS,
  LOGOUT_SUCCESS,
} from '../actions/types';

const initialState = {
  token: null,
  isAuthenticated: null,
  isLoading: false,
  user: null,
};

export default (state, action) => {
  // Resolve lazily so a token written after import (or a stubbed store) is
  // still seen on the first reducer call.
  if (state === undefined) {
    state = { ...initialState, token: readToken() };
  }
  switch (action.type) {
    case USER_LOADING:
      return {
        ...state,
        isLoading: true,
      };
    case USER_LOADED:
      return {
        ...state,
        isAuthenticated: true,
        isLoading: false,
        user: action.payload,
      };
    case LOGIN_SUCCESS:
      writeToken(action.payload.token);
      return {
        ...state,
        ...action.payload,
        isAuthenticated: true,
        isLoading: false,
      };
    case AUTH_ERROR:
    case LOGIN_FAIL:
    case LOGOUT_SUCCESS:
      clearToken();
      return {
        ...state,
        token: null,
        isAuthenticated: false,
        isLoading: false,
        user: null,
      };

    default:
      return state;
  }
};
