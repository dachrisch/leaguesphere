/**
 * The API seam for the template library (``components/modals/TemplateLibraryModal*``).
 *
 * ``TemplateLibraryModal``, ``TemplateList`` and ``TeamPickerStep`` used to
 * import ``api/designerApi`` directly. They call through this hook instead
 * (same seam as ``useDesignerActions``): the default implementation forwards
 * to the real module **at call time**, so a module mock or spy installed by a
 * test still takes effect, and a test can inject a stub with
 * ``useTemplateLibraryActions(api)`` or mock this hook.
 */

import { designerApi } from '../../api/designerApi';

export interface TemplateLibraryActionsApi {
  listTemplates: typeof designerApi.listTemplates;
  cloneTemplate: typeof designerApi.cloneTemplate;
  deleteTemplate: typeof designerApi.deleteTemplate;
  createTeamsBulk: typeof designerApi.createTeamsBulk;
  getLeagueTeams: typeof designerApi.getLeagueTeams;
  getConfig: typeof designerApi.getConfig;
}

export const liveTemplateLibraryActionsApi: TemplateLibraryActionsApi = {
  listTemplates: (...args) => designerApi.listTemplates(...args),
  cloneTemplate: (...args) => designerApi.cloneTemplate(...args),
  deleteTemplate: (...args) => designerApi.deleteTemplate(...args),
  createTeamsBulk: (...args) => designerApi.createTeamsBulk(...args),
  getLeagueTeams: (...args) => designerApi.getLeagueTeams(...args),
  getConfig: (...args) => designerApi.getConfig(...args),
};

export function useTemplateLibraryActions(
  api: TemplateLibraryActionsApi = liveTemplateLibraryActionsApi
): TemplateLibraryActionsApi {
  return api;
}
