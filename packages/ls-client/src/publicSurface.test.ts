/**
 * Characterization of the package's runtime surface (Phase 8, C2).
 *
 * The generated API types are re-exported as types only; they must not change
 * what a consumer gets at runtime. This pins the export list before the
 * generator lands.
 */
import * as client from './index';

const RUNTIME_EXPORTS = [
  'DEFAULT_LOGIN_URL',
  'EVENTS',
  'EVENT_CODES',
  'LEAGUE_BOOT_ID',
  'LsApiError',
  'NO_PERMISSIONS',
  'PERMISSIONS_PATH',
  'REQUEST_ACCESS_DIALOG_ID',
  'REQUEST_ACCESS_PATH',
  'TOKEN_KEY',
  'can',
  'clearToken',
  'createAuth',
  'createClient',
  'createPermissions',
  'createTrackEvent',
  'eventLabelKey',
  'labelOf',
  'offerAccessRequest',
  'parseRetryAfter',
  'readLeagueBoot',
  'readLoginUrl',
  'readToken',
  'refusalOf',
  'requestAccessUrl',
  'selectTrackEvent',
  'setLanguageProvider',
  'snapshotUrl',
  'wireOf',
  'writeToken',
];

describe('ls-client public runtime surface', () => {
  it('exports exactly the documented names', () => {
    expect(Object.keys(client).sort()).toEqual(RUNTIME_EXPORTS);
  });
});
