/**
 * The API seam for ``TeamSelectionModal``.
 *
 * The modal used to import ``api/designerApi`` directly. It calls through
 * this hook instead (same seam as ``useDesignerActions``): the default
 * implementation forwards to the real module **at call time**, so a module
 * mock or spy installed by a test still takes effect, and a test can inject a
 * stub with ``useTeamSelectionActions(api)`` or mock this hook.
 */

import { designerApi } from '../../api/designerApi';

export interface TeamSelectionActionsApi {
  getLeagueTeams: typeof designerApi.getLeagueTeams;
}

export const liveTeamSelectionActionsApi: TeamSelectionActionsApi = {
  getLeagueTeams: (...args) => designerApi.getLeagueTeams(...args),
};

export function useTeamSelectionActions(
  api: TeamSelectionActionsApi = liveTeamSelectionActionsApi
): TeamSelectionActionsApi {
  return api;
}
