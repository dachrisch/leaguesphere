import { describe, expect, it } from 'vitest';

import { snapshotUrl } from '../lib/api';

/**
 * Characterization of the public widget snapshot URL builder. These pins are
 * written before `snapshotUrl` moves into packages/ls-client; the identical
 * file is run again against the re-export after the move, so a change in any
 * query parameter, its order or its encoding fails the layer.
 */
describe('snapshotUrl characterization', () => {
  it('builds the games-only url when no team is selected', () => {
    expect(snapshotUrl([])).toBe('/api/snapshot/?include=games');
    expect(snapshotUrl([], {})).toBe('/api/snapshot/?include=games');
  });

  it('appends one team parameter per id, in input order', () => {
    expect(snapshotUrl([159])).toBe('/api/snapshot/?team=159&include=games');
    expect(snapshotUrl([159, 287, 3])).toBe(
      '/api/snapshot/?team=159&team=287&team=3&include=games'
    );
  });

  it('preserves non-positive team ids verbatim', () => {
    expect(snapshotUrl([0, -1])).toBe('/api/snapshot/?team=0&team=-1&include=games');
  });

  it('appends each optional filter in the historical order after include', () => {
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

  it('appends optional filters independently (none / one / all undefined)', () => {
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

  it('joins includes with commas and url-encodes the comma', () => {
    expect(snapshotUrl([159], { include: [] })).toBe(
      '/api/snapshot/?team=159&include='
    );
    expect(snapshotUrl([159], { include: ['teams'] })).toBe(
      '/api/snapshot/?team=159&include=teams'
    );
    expect(
      snapshotUrl([159], { include: ['games', 'teams', 'standings', 'live'] })
    ).toBe(
      '/api/snapshot/?team=159&include=games%2Cteams%2Cstandings%2Clive'
    );
  });

  it('url-encodes filter values with reserved and whitespace characters', () => {
    expect(snapshotUrl([159], { year: '20 26/27' })).toBe(
      '/api/snapshot/?team=159&include=games&year=20+26%2F27'
    );
    expect(snapshotUrl([159], { dateFrom: '2026&05' })).toBe(
      '/api/snapshot/?team=159&include=games&date_from=2026%2605'
    );
  });

  it('does not mutate the caller\'s team array or filter object', () => {
    const teams = [159, 287];
    const filters = { season: 5, include: ['games', 'live'] as const };
    const snapshot = [...teams];
    const filterSnapshot = { ...filters, include: [...filters.include] };

    snapshotUrl(teams, filters);

    expect(teams).toEqual(snapshot);
    expect(filters).toEqual(filterSnapshot);
  });
});
