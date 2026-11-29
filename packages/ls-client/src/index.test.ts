import { describe, expect, it } from 'vitest';

import { snapshotUrl, type SnapshotFilters } from './index';

describe('snapshotUrl', () => {
  it('defaults to games-only with no teams', () => {
    expect(snapshotUrl([])).toBe('/api/snapshot/?include=games');
  });

  it('appends one team parameter per id in order', () => {
    expect(snapshotUrl([159])).toBe('/api/snapshot/?team=159&include=games');
    expect(snapshotUrl([159, 287, 3])).toBe(
      '/api/snapshot/?team=159&team=287&team=3&include=games'
    );
    expect(snapshotUrl([0, -1])).toBe(
      '/api/snapshot/?team=0&team=-1&include=games'
    );
  });

  it('appends every optional filter after include', () => {
    expect(
      snapshotUrl([159], {
        season: 5,
        year: '2026',
        league: 8,
        dateFrom: '2026-05-09',
        dateTo: '2026-05-10',
      })
    ).toBe(
      '/api/snapshot/?team=159&include=games&season=5&year=2026&league=8' +
        '&date_from=2026-05-09&date_to=2026-05-10'
    );
  });

  it('treats zero and empty-string filter values as supplied', () => {
    expect(snapshotUrl([159], { season: 0 })).toBe(
      '/api/snapshot/?team=159&include=games&season=0'
    );
    expect(snapshotUrl([159], { year: '' })).toBe(
      '/api/snapshot/?team=159&include=games&year='
    );
    expect(snapshotUrl([159], { league: 0 })).toBe(
      '/api/snapshot/?team=159&include=games&league=0'
    );
    expect(snapshotUrl([159], { dateFrom: '' })).toBe(
      '/api/snapshot/?team=159&include=games&date_from='
    );
    expect(snapshotUrl([159], { dateTo: '' })).toBe(
      '/api/snapshot/?team=159&include=games&date_to='
    );
  });

  it('joins includes with an encoded comma', () => {
    expect(snapshotUrl([159], { include: [] })).toBe(
      '/api/snapshot/?team=159&include='
    );
    expect(
      snapshotUrl([159], { include: ['games', 'teams', 'standings', 'live'] })
    ).toBe('/api/snapshot/?team=159&include=games%2Cteams%2Cstandings%2Clive');
  });

  it('url-encodes reserved and whitespace characters in filter values', () => {
    expect(snapshotUrl([159], { year: '20 26/27' })).toBe(
      '/api/snapshot/?team=159&include=games&year=20+26%2F27'
    );
    expect(snapshotUrl([159], { dateFrom: '2026&05' })).toBe(
      '/api/snapshot/?team=159&include=games&date_from=2026%2605'
    );
  });

  it('does not mutate its inputs', () => {
    const teams = [159, 287];
    const filters: SnapshotFilters = { season: 5, include: ['games', 'live'] };
    snapshotUrl(teams, filters);
    expect(teams).toEqual([159, 287]);
    expect(filters).toEqual({ season: 5, include: ['games', 'live'] });
  });
});
