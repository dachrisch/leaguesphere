/**
 * The API seam for the gameday migration flow (``components/migration``).
 *
 * ``MigrateGamedayRunner`` used to import ``api/gamedayApi`` directly. It
 * calls through this hook instead (same seam as ``useDesignerActions``): the
 * default implementation forwards to the real module **at call time**, so a
 * module mock or spy installed by a test still takes effect, and a test can
 * inject a stub with ``useMigrationActions(api)`` or mock this hook.
 */

import { gamedayApi } from '../../api/gamedayApi';

export interface MigrationActionsApi {
  getMigrationPlan: typeof gamedayApi.getMigrationPlan;
  getGameday: typeof gamedayApi.getGameday;
  updateDesignerState: typeof gamedayApi.updateDesignerState;
}

export const liveMigrationActionsApi: MigrationActionsApi = {
  getMigrationPlan: (...args) => gamedayApi.getMigrationPlan(...args),
  getGameday: (...args) => gamedayApi.getGameday(...args),
  updateDesignerState: (...args) => gamedayApi.updateDesignerState(...args),
};

export function useMigrationActions(
  api: MigrationActionsApi = liveMigrationActionsApi
): MigrationActionsApi {
  return api;
}
