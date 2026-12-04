/**
 * Compile-time pins for the friendly generated-type names (Phase 8, C2).
 *
 * The module is type-only, so this test proves the aliases resolve and the
 * field names are the wire names the apps expect.
 */
import type { CurrentUser, Gameday, TeamDirectoryEntry } from './api-types';

const GAMEDAY: Gameday = {
  id: 1,
  name: 'Spieltag',
  date: '2026-05-01',
  start: '10:00',
  updated_at: '2026-05-01T10:00:00+02:00',
  season: 1,
  league: 2,
  league_display: 'Flag Liga',
  author: 3,
};

const TEAM: TeamDirectoryEntry = {
  id: 4,
  name: 'Wallstadt',
  description: 'WAL',
  logo: null,
};

const USER: CurrentUser = { id: 5, username: 'coach' };

describe('generated API aliases', () => {
  it('are the wire shapes the apps consume', () => {
    expect(GAMEDAY.name).toBe('Spieltag');
    expect(TEAM.description).toBe('WAL');
    expect(USER.username).toBe('coach');
  });
});
