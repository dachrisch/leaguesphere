/**
 * Characterization of the team-directory row (Phase 8, C3e).
 *
 * `GET /api/teams/` answers `TeamSerializer` rows; these field names are the
 * contract the generator must match.
 */
import type { TeamDirectoryEntry } from '../lib/types';

const ENTRY: TeamDirectoryEntry = {
  id: 1,
  name: 'Wallstadt',
  description: 'WAL',
  logo: null,
  club: null,
  club_name: 'WAL',
  category: '',
  category_label: '',
  fan_name: 'WAL',
};

describe('TeamDirectoryEntry', () => {
  it('carries the wire field names', () => {
    expect(Object.keys(ENTRY).sort()).toEqual([
      'category',
      'category_label',
      'club',
      'club_name',
      'description',
      'fan_name',
      'id',
      'logo',
      'name',
    ]);
  });
});
