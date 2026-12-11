import {apiGet} from './utils/api';
import {OFFICIALS_GET_TEAM_OFFICIALS,
  OFFICIALS_GET_TEAM_OFFICIALS_LOADING,
  OFFICIALS_GET_TEAM_OFFICIALS_ERROR,
  OFFICIALS_SEARCH_FOR_OFFICIALS} from './types';

// `game` names the game the crew is for: the server decides on it who may load
// the picker and who sees the names unmasked (RBAC R3-4).
export const getTeamOfficials = (team, game) => {
  return (dispatch) => {
    dispatch({type: OFFICIALS_GET_TEAM_OFFICIALS_LOADING});
    dispatch(apiGet(
        `/api/officials/team/${team}/list?game=${game}`,
        OFFICIALS_GET_TEAM_OFFICIALS,
        OFFICIALS_GET_TEAM_OFFICIALS_ERROR,
    ));
  };
};

export const searchForOfficials = (team, name, game) => {
  return apiGet(
      `/api/officials/search/exclude/team/${team}/list?name=${encodeURIComponent(name)}&game=${game}`,
      OFFICIALS_SEARCH_FOR_OFFICIALS,
  );
};
