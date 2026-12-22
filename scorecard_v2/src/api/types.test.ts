/**
 * Characterization of the scorecard v2 wire types (Phase 8, C3d).
 *
 * Pins the field names of the gameday, directory and session-user shapes
 * before they are derived from the generated contract.
 */
import type { CurrentUser } from '../app/load';
import type { Gameday } from './types';
import type { TeamDirectoryEntry } from './teams';

const GAMEDAY: Gameday = {
  id: 1,
  name: 'Spieltag',
  season: 2026,
  league: 2,
  league_display: 'Flag Liga',
  date: '2026-05-01',
  start: '10:00',
  format: '5v5',
  author: 3,
  address: 'Sportplatz',
  status: 'PUBLISHED',
  published_at: '2026-04-30T18:00:00+02:00',
  updated_at: '2026-04-30T18:00:00+02:00',
  resource_urls: [],
};

const TEAM: TeamDirectoryEntry = {
  id: 4,
  name: 'Wallstadt',
  description: 'WAL',
  logo: null,
  club: null,
  club_name: 'WAL',
  category: '',
  category_label: '',
  fan_name: 'WAL',
  former_names: [],
};

const USER: CurrentUser = { id: 5, username: 'coach' };

describe('scorecard v2 wire types', () => {
  it('keep the field names the endpoints send', () => {
    expect(Object.keys(GAMEDAY).sort()).toEqual([
      'address',
      'author',
      'date',
      'format',
      'id',
      'league',
      'league_display',
      'name',
      'published_at',
      'resource_urls',
      'season',
      'start',
      'status',
      'updated_at',
    ]);
    expect(Object.keys(TEAM).sort()).toEqual([
      'category',
      'category_label',
      'club',
      'club_name',
      'description',
      'fan_name',
      'former_names',
      'id',
      'logo',
      'name',
    ]);
    expect(Object.keys(USER).sort()).toEqual(['id', 'username']);
  });
});
