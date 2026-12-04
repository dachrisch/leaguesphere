/**
 * The API seam for the gameday dashboard (``components/dashboard``).
 *
 * ``GamedayDashboard`` used to import ``api/gamedayApi`` directly. It calls
 * through this hook instead (same seam as ``useDesignerActions``): the default
 * implementation forwards to the real module **at call time**, so a module
 * mock or spy installed by a test still takes effect, and a test can inject a
 * stub with ``useDashboardActions(api)`` or mock this hook.
 */

import { gamedayApi } from '../../api/gamedayApi';

export interface DashboardActionsApi {
  listGamedays: typeof gamedayApi.listGamedays;
  getGameday: typeof gamedayApi.getGameday;
  createGameday: typeof gamedayApi.createGameday;
  deleteGameday: typeof gamedayApi.deleteGameday;
  listSeasons: typeof gamedayApi.listSeasons;
  listLeagues: typeof gamedayApi.listLeagues;
}

export const liveDashboardActionsApi: DashboardActionsApi = {
  listGamedays: (...args) => gamedayApi.listGamedays(...args),
  getGameday: (...args) => gamedayApi.getGameday(...args),
  createGameday: (...args) => gamedayApi.createGameday(...args),
  deleteGameday: (...args) => gamedayApi.deleteGameday(...args),
  listSeasons: (...args) => gamedayApi.listSeasons(...args),
  listLeagues: (...args) => gamedayApi.listLeagues(...args),
};

export function useDashboardActions(
  api: DashboardActionsApi = liveDashboardActionsApi
): DashboardActionsApi {
  return api;
}
