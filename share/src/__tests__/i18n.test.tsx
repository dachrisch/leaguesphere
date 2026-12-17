import { render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import i18n from '../i18n/testConfig';
import { detectShareLanguage } from '../i18n/detection';
import { formatDate, GameRow } from '../components/GameRow';
import { StandingsTable } from '../components/StandingsTable';
import { TeamBlock } from '../components/TeamBlock';
import { App as WidgetApp } from '../widget/App';
import type { LeagueTable } from '../lib/types';
import type { ScheduleEntry } from '../lib/schedule';

const table: LeagueTable = {
  league: { id: 1, name: 'Testliga' },
  season: { id: 1, name: '2026' },
  ranking: ['win_points'],
  rows: [
    {
      team_id: 1,
      team__description: 'Team A',
      group: null,
      rank: 1,
      games_played: 1,
      wins: 1,
      draws: 0,
      losses: 0,
      pf: 7,
      pa: 0,
      diff: 7,
      win_points: 2,
      win_quotient: 0.625,
    },
  ],
} as unknown as LeagueTable;

describe('detectShareLanguage', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('prefers the cookie over localStorage', () => {
    vi.spyOn(document, 'cookie', 'get').mockReturnValue('django_language=en');
    vi.spyOn(Storage.prototype, 'getItem').mockReturnValue('de');

    expect(detectShareLanguage()).toBe('en');
  });

  it('uses localStorage when the cookie is absent', () => {
    vi.spyOn(document, 'cookie', 'get').mockReturnValue('');
    vi.spyOn(Storage.prototype, 'getItem').mockReturnValue('en');

    expect(detectShareLanguage()).toBe('en');
  });

  it('uses the navigator language when nothing else is stored', () => {
    vi.spyOn(document, 'cookie', 'get').mockReturnValue('');
    vi.spyOn(Storage.prototype, 'getItem').mockReturnValue(null);
    Object.defineProperty(window.navigator, 'language', {
      configurable: true,
      get: () => 'en-GB',
    });

    expect(detectShareLanguage()).toBe('en');
  });

  it('falls back to German when no source has a language', () => {
    vi.spyOn(document, 'cookie', 'get').mockReturnValue('');
    vi.spyOn(Storage.prototype, 'getItem').mockReturnValue(null);
    Object.defineProperty(window.navigator, 'language', {
      configurable: true,
      get: () => undefined,
    });

    expect(detectShareLanguage()).toBe('de');
  });

  it('falls back to German when cookies and localStorage both throw', () => {
    vi.spyOn(document, 'cookie', 'get').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError');
    });
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError');
    });
    Object.defineProperty(window.navigator, 'language', {
      configurable: true,
      get: () => 'xx-XX',
    });

    expect(detectShareLanguage()).toBe('de');
  });
});

describe('share renders in both languages', () => {
  afterEach(async () => {
    await i18n.changeLanguage('de');
  });

  it('formats dates for the active language', async () => {
    expect(formatDate('2026-08-15')).toBe('15.08.2026');

    await i18n.changeLanguage('en');

    expect(formatDate('2026-08-15')).toBe('15/08/2026');
  });

  it('renders the standings table in German by default', () => {
    render(<StandingsTable table={table} highlightTeamIds={[]} />);

    expect(screen.getByText('Rang')).toBeInTheDocument();
    expect(screen.getByText('Pkt')).toBeInTheDocument();
  });

  it('renders the standings table in English', async () => {
    await i18n.changeLanguage('en');

    render(<StandingsTable table={table} highlightTeamIds={[]} />);

    expect(screen.getByText('Rank')).toBeInTheDocument();
    expect(screen.getByText('Pts')).toBeInTheDocument();
  });

  it('formats the quotient for the active language', async () => {
    const quotientTable = {
      ...table,
      ranking: ['win_quotient'],
      rows: [{ ...table.rows[0], win_quotient: 0.625 }],
    } as unknown as LeagueTable;

    const first = render(
      <StandingsTable table={quotientTable} highlightTeamIds={[]} />
    );
    expect(screen.getByText('0,625')).toBeInTheDocument();
    first.unmount();

    await i18n.changeLanguage('en');
    render(<StandingsTable table={quotientTable} highlightTeamIds={[]} />);
    expect(screen.getByText('0.625')).toBeInTheDocument();
  });

  it('renders the live badge from the catalog in both languages', async () => {
    const liveEntry = {
      gameId: 1,
      date: '2026-01-01',
      isHome: true,
      opponent: 'X',
      opponentLogo: null,
      isFinal: false,
      homeScore: 0,
      awayScore: 0,
      isLive: true,
      time: '10:00',
    } as unknown as ScheduleEntry;

    render(<GameRow entry={liveEntry} />);
    expect(screen.getByText('LIVE')).toBeInTheDocument();

    await i18n.changeLanguage('en');
    render(<GameRow entry={liveEntry} />);
    expect(screen.getAllByText('LIVE')).toHaveLength(2);
  });

  it('renders the load error in English', async () => {
    await i18n.changeLanguage('en');
    window.history.replaceState({}, '', '/?t=1');
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new Error('offline');
      })
    );
    try {
      render(<WidgetApp />);

      expect(
        await screen.findByText('Data could not be loaded.', {}, { timeout: 5000 })
      ).toBeInTheDocument();
    } finally {
      vi.unstubAllGlobals();
      window.history.replaceState({}, '', '/');
    }
  });

  it('renders the show-more button when past games are hidden', () => {
    const entry = {
      gameId: 1,
      date: '2026-01-01',
      isHome: true,
      opponent: 'X',
      opponentLogo: null,
      isFinal: true,
      homeScore: 7,
      awayScore: 0,
      isLive: false,
      time: '10:00',
    };
    const past = [
      entry,
      { ...entry, gameId: 2, date: '2026-01-02' },
    ] as unknown as ScheduleEntry[];

    render(
      <TeamBlock
        past={past}
        upcoming={[]}
        teamName="Team A"
        showPast
        showFuture={false}
        pastLimit={1}
        futureLimit={0}
        showTitle={false}
        showAllPast={false}
        onShowAllPast={() => {}}
      />
    );

    expect(screen.getByRole('button', { name: 'Weitere 1 anzeigen' })).toBeInTheDocument();
  });

  it('renders the widget empty configuration without a query', () => {
    window.history.replaceState({}, '', '/');

    render(<WidgetApp />);

    expect(screen.getByText('Kein Team konfiguriert.')).toBeInTheDocument();
  });

  it('renders the team schedule sections from the catalog', async () => {
    await i18n.changeLanguage('en');

    render(
      <TeamBlock
        past={[]}
        upcoming={[]}
        teamName="Team A"
        showPast
        showFuture
        pastLimit={3}
        futureLimit={3}
        showTitle={false}
        showAllPast={false}
        onShowAllPast={() => {}}
      />
    );

    expect(screen.getByText('Past games')).toBeInTheDocument();
    expect(screen.getByText('Upcoming games')).toBeInTheDocument();
  });
});
