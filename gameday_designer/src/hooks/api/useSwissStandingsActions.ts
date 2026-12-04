/**
 * The API seam for ``SwissStandingsPanel``.
 *
 * The panel used to import ``api/designerApi`` directly. It calls through this
 * hook instead (same seam as ``useDesignerActions``): the default
 * implementation forwards to the real module **at call time**, so a module
 * mock or spy installed by a test still takes effect, and a test can inject a
 * stub with ``useSwissStandingsActions(api)`` or mock this hook.
 */

import { designerApi } from '../../api/designerApi';

export type { SwissStandings } from '../../api/designerApi';

export interface SwissStandingsActionsApi {
  getSwissStandings: typeof designerApi.getSwissStandings;
}

export const liveSwissStandingsActionsApi: SwissStandingsActionsApi = {
  getSwissStandings: (...args) => designerApi.getSwissStandings(...args),
};

export function useSwissStandingsActions(
  api: SwissStandingsActionsApi = liveSwissStandingsActionsApi
): SwissStandingsActionsApi {
  return api;
}
