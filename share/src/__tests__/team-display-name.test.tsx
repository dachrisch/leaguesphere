import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { LiveCard } from '../components/LiveCard';
import i18n from '../i18n/testConfig';
import { teamDisplayName } from '../lib/teams';
import type { LiveGame, Snapshot, SnapshotTeam } from '../lib/types';
import { makeSnapshot } from './fixtures';

function snapshotWithTeam(team: SnapshotTeam): Snapshot {
  return {
    ...makeSnapshot([]),
    teams: { '200': team },
  };
}

const result = { id: 2, team_id: 200, team_name: 'Ren', fh: 0, sh: 0, pa: 0, isHome: false };

describe('teamDisplayName', () => {
  it('uses the resolved hierarchy and composes badge and suffix', () => {
    const snapshot = snapshotWithTeam({
      name: 'NR',
      description: 'Nürnberg Renegades e.V. Herren',
      logo: null,
      display_name: 'Nürnberg Renegades',
      display_badge: 'adults',
      display_suffix: '',
    });
    expect(teamDisplayName(snapshot, result)).toBe('Nürnberg Renegades Erwachsene');
  });

  it('keeps team brand overrides without adding a badge', () => {
    const snapshot = snapshotWithTeam({
      name: 'LL',
      description: 'SV BVB 49 e.V. Herren',
      logo: null,
      display_name: 'Lichtenberg Lions',
      display_badge: '',
      display_suffix: '',
    });
    expect(teamDisplayName(snapshot, result)).toBe('Lichtenberg Lions');
  });

  it('appends the deterministic suffix', () => {
    const snapshot = snapshotWithTeam({
      name: 'A',
      description: 'Club A',
      logo: null,
      display_name: 'Club Same',
      display_badge: '',
      display_suffix: 'II',
    });
    expect(teamDisplayName(snapshot, result)).toBe('Club Same II');
  });

  it('falls back to description and result code for old snapshots or placeholders', () => {
    const snapshot = snapshotWithTeam({
      name: 'Ren',
      description: 'Old Description',
      logo: null,
    });
    expect(teamDisplayName(snapshot, result)).toBe('Old Description');
    expect(teamDisplayName(makeSnapshot([]), result)).toBe('Ren');
    expect(teamDisplayName(snapshot, null)).toBe('');
  });

  it('translates the category badge and avoids duplicating it', async () => {
    const snapshot = snapshotWithTeam({
      name: 'U13',
      description: 'Augsburg Centurions U13',
      logo: null,
      display_name: 'Augsburg Centurions',
      display_badge: 'u13',
      display_suffix: '',
    });
    expect(teamDisplayName(snapshot, result)).toBe('Augsburg Centurions U13');
    await i18n.changeLanguage('en');
    const adults = snapshotWithTeam({
      name: 'A',
      description: 'Augsburg Centurions Herren',
      logo: null,
      display_name: 'Augsburg Centurions',
      display_badge: 'adults',
      display_suffix: '',
    });
    expect(teamDisplayName(adults, result)).toBe('Augsburg Centurions Adults');
    const unknown = snapshotWithTeam({
      name: 'U',
      description: 'Unknown Category',
      logo: null,
      display_name: 'Club',
      display_badge: 'youth',
      display_suffix: '',
    });
    expect(teamDisplayName(unknown, result)).toBe('Club');
    await i18n.changeLanguage('de');
  });
});

describe('LiveCard', () => {
  it('prefers the resolved display name on a live card', () => {
    const game: LiveGame = {
      gameId: 1,
      status: '1. Halbzeit',
      time: '10:00',
      home: { name: 'Home', display_name: 'Lichtenberg Lions', score: 7, isInPossession: true },
      away: { name: 'Away', display_name: 'Nürnberg Renegades', score: 0, isInPossession: false },
      ticks: [],
    };
    render(<LiveCard game={game} />);
    expect(screen.getByText('Lichtenberg Lions')).toBeInTheDocument();
    expect(screen.getByText('Nürnberg Renegades')).toBeInTheDocument();
  });
});
