/**
 * The API seam for ``GamedayMetadataAccordion``.
 *
 * The accordion used to import ``api/gamedayApi`` directly. It calls through
 * this hook instead (same seam as ``useDesignerActions``): the default
 * implementation forwards to the real module **at call time**, so a module
 * mock or spy installed by a test still takes effect, and a test can inject a
 * stub with ``useGamedayMetadataActions(api)`` or mock this hook.
 */

import { gamedayApi } from '../../api/gamedayApi';

export interface GamedayMetadataActionsApi {
  listSeasons: typeof gamedayApi.listSeasons;
  listLeagues: typeof gamedayApi.listLeagues;
  getGameday: typeof gamedayApi.getGameday;
  patchGameday: typeof gamedayApi.patchGameday;
}

export const liveGamedayMetadataActionsApi: GamedayMetadataActionsApi = {
  listSeasons: (...args) => gamedayApi.listSeasons(...args),
  listLeagues: (...args) => gamedayApi.listLeagues(...args),
  getGameday: (...args) => gamedayApi.getGameday(...args),
  patchGameday: (...args) => gamedayApi.patchGameday(...args),
};

export function useGamedayMetadataActions(
  api: GamedayMetadataActionsApi = liveGamedayMetadataActionsApi
): GamedayMetadataActionsApi {
  return api;
}
