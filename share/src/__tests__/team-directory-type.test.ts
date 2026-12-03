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
};

describe('TeamDirectoryEntry', () => {
  it('carries the wire field names', () => {
    expect(Object.keys(ENTRY).sort()).toEqual([
      'description',
      'id',
      'logo',
      'name',
    ]);
  });
});
