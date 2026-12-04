/**
 * The API seam for the list canvas.
 *
 * ``ListDesignerApp`` and ``StageSection`` used to import ``api/*`` modules
 * directly, which made them untestable without module mocking and is the
 * import the N4 gate forbids. They call through this hook instead; the
 * default implementation forwards to the real modules **at call time**, so a
 * ``vi.spyOn``/``vi.mock`` on those modules still takes effect, and a test can
 * inject a stub with ``useDesignerActions(api)``.
 */

import { designerApi } from '../../api/designerApi';
import type {
  SwissGenerateOverrides,
  SwissRoundPreview,
} from '../../api/designerApi';
import { gamedayApi } from '../../api/gamedayApi';
import type { Gameday } from '../../types/api';

export type {
  SwissGenerateOverrides,
  SwissGeneratePairingOverride,
  SwissRoundPreview,
} from '../../api/designerApi';

export interface DesignerActionsApi {
  setupSwissTournament: typeof designerApi.setupSwissTournament;
  generateSwissRound: typeof designerApi.generateSwissRound;
  previewSwissRound: typeof designerApi.previewSwissRound;
  updateSwissRoundTimes: typeof designerApi.updateSwissRoundTimes;
  getGamedayGames: typeof gamedayApi.getGamedayGames;
  updateGameResult: typeof gamedayApi.updateGameResult;
  updateGameResultDetail: typeof gamedayApi.updateGameResultDetail;
  publish: typeof gamedayApi.publish;
  deleteGameday: typeof gamedayApi.deleteGameday;
  autoAssignOfficials: typeof gamedayApi.autoAssignOfficials;
  patchGameday: typeof gamedayApi.patchGameday;
}

/**
 * Call-time forwarding to the real API modules.
 *
 * Each member reads the module property when called (not at import), so a
 * module mock or spy installed by a test is still honoured.
 */
export const liveDesignerActionsApi: DesignerActionsApi = {
  setupSwissTournament: (gamedayId, payload) =>
    designerApi.setupSwissTournament(gamedayId, payload),
  generateSwissRound: (gamedayId, overrides?: SwissGenerateOverrides) =>
    designerApi.generateSwissRound(gamedayId, overrides),
  previewSwissRound: (gamedayId) =>
    designerApi.previewSwissRound(gamedayId) as Promise<SwissRoundPreview>,
  updateSwissRoundTimes: (gamedayId, times) =>
    designerApi.updateSwissRoundTimes(gamedayId, times),
  getGamedayGames: (gamedayId: number) => gamedayApi.getGamedayGames(gamedayId),
  updateGameResult: (gameId, scores) =>
    gamedayApi.updateGameResult(gameId, scores),
  updateGameResultDetail: (gameId, scores) =>
    gamedayApi.updateGameResultDetail(gameId, scores),
  publish: (gamedayId: number) => gamedayApi.publish(gamedayId),
  deleteGameday: (gamedayId: number) => gamedayApi.deleteGameday(gamedayId),
  autoAssignOfficials: (gamedayId: number) =>
    gamedayApi.autoAssignOfficials(gamedayId),
  patchGameday: (gamedayId: number, data: Partial<Gameday>) =>
    gamedayApi.patchGameday(gamedayId, data),
};

export function useDesignerActions(
  api: DesignerActionsApi = liveDesignerActionsApi
): DesignerActionsApi {
  return api;
}
