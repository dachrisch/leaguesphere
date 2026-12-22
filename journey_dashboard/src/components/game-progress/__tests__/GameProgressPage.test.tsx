import { describe, it, expect, vi, beforeEach } from 'vitest';
import { act, render, screen, fireEvent } from '@testing-library/react';
import GameProgressPage from '../GameProgressPage';
import { useGameProgress } from '../hooks/useGameProgress';
import { useClubMetrics } from '../hooks/useClubMetrics';

import { GameProgressState } from '../../../types/progressTypes';

vi.mock('../hooks/useGameProgress');
vi.mock('../hooks/useClubMetrics');
vi.mock('../../../i18n/useTypedTranslation', () => ({
  useTypedTranslation: () => ({
    t: (key: string, params?: Record<string, string | number>) => {
      if (key === 'ui:gameProgress.state.loading') return 'Loading...';
      if (key === 'ui:gameProgress.state.error') return `Error: ${params?.message}`;
      if (key === 'ui:gameProgress.state.empty') return 'No games found';
      if (key === 'ui:gameProgress.section.live') return `Live (${params?.count} Games)`;
      if (key === 'ui:gameProgress.section.today_top') return 'Today';
      if (key === 'ui:gameProgress.section.today_results') return `Results (${params?.count} Gamedays)`;
      if (key === 'ui:gameProgress.section.outlook') return 'Outlook';
      if (key === 'ui:gameProgress.filters.league') return 'League';
      if (key === 'ui:gameProgress.filters.season') return 'Season';
      if (key === 'ui:gameProgress.filters.club') return 'Club';
      if (key === 'ui:gameProgress.filters.allClubs') return 'All clubs';
      if (key === 'ui:gameProgress.filters.loadingClubs') return 'Loading clubs...';
      if (key === 'ui:gameProgress.filters.noClubs') return 'No clubs available';
      if (key === 'ui:gameProgress.filters.leaguePlaceholder') return 'Filter league';
      if (key === 'ui:gameProgress.filters.seasonPlaceholder') return 'Filter season';
      if (key === 'ui:gameProgress.clubMetrics.title') return 'Club overview';
      if (key === 'ui:gameProgress.clubMetrics.loading') return 'Loading club metrics...';
      if (key === 'ui:gameProgress.clubMetrics.error') return 'Unable to load club metrics.';
      if (key === 'ui:gameProgress.clubMetrics.selectClub') return 'Select a club';
      return key;
    },
  }),
}));

// Mock GamedayCard to avoid deep rendering issues in this test
vi.mock('../GamedayCard', () => ({
  default: ({ gameday }: { gameday: { name: string } }) => <div data-testid="gameday-card">{gameday.name}</div>
}));

const clubMetricsBase = {
  window: { start: '2026-12-15', end: '2027-01-05' },
  clubs: [
    { id: 1, name: 'SV BVB 49 e.V.', display_name: 'Lichtenberg Lions', slug: 'augsburg-centurions' },
    { id: 2, name: 'Other Club', display_name: '', slug: 'other-club' },
  ],
  club: null,
};

describe('GameProgressPage', () => {
  const baseState: GameProgressState = {
    loading: false,
    error: null,
    gamedays: [],
    live: [],
    soon: [],
    today: [],
    recent: [],
    upcoming: [],
    totalLiveGames: 0,
    totalPlayedGamesToday: 0,
    todayGamedayCount: 0,
  };

  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(useClubMetrics).mockReturnValue({
      data: clubMetricsBase,
      loading: false,
      error: null,
    });
  });

  it('should show "Today" header when gamedays exist but none are live or played', () => {
    vi.mocked(useGameProgress).mockReturnValue({
      ...baseState,
      gamedays: [{ id: 1 }] as unknown as GameProgressState['gamedays'],
      live: [{ id: 1, name: 'Upcoming Today' }] as unknown as GameProgressState['live'],
      refetch: vi.fn(),
    });

    render(<GameProgressPage />);
    expect(screen.getByText('Today')).toBeDefined();
  });

  it('should show "Live" header when games are actually in progress', () => {
    vi.mocked(useGameProgress).mockReturnValue({
      ...baseState,
      gamedays: [{ id: 1 }] as unknown as GameProgressState['gamedays'],
      live: [{ id: 1, name: 'Live Gameday' }] as unknown as GameProgressState['live'],
      totalLiveGames: 3,
      refetch: vi.fn(),
    });

    render(<GameProgressPage />);
    expect(screen.getByText('Live (3 Games)')).toBeDefined();
  });

  it('should show "Results" header when games are finished but none are live', () => {
    vi.mocked(useGameProgress).mockReturnValue({
      ...baseState,
      gamedays: [{ id: 1 }] as unknown as GameProgressState['gamedays'],
      live: [{ id: 1, name: 'Finished Today' }] as unknown as GameProgressState['live'],
      totalPlayedGamesToday: 10,
      refetch: vi.fn(),
    });

    render(<GameProgressPage />);
    expect(screen.getByText('Results (1 Gamedays)')).toBeDefined();
  });

  it('shows the feed loading, error and empty states alongside the filters', () => {
    vi.mocked(useGameProgress).mockReturnValue({
      ...baseState,
      loading: true,
      refetch: vi.fn(),
    });
    const { rerender } = render(<GameProgressPage />);
    expect(screen.getByText('Loading...')).toBeDefined();
    expect(screen.getByLabelText('Club')).toBeDefined();

    vi.mocked(useGameProgress).mockReturnValue({
      ...baseState,
      error: new Error('boom'),
      refetch: vi.fn(),
    });
    rerender(<GameProgressPage />);
    expect(screen.getByText('Error: boom')).toBeDefined();

    vi.mocked(useGameProgress).mockReturnValue({
      ...baseState,
      refetch: vi.fn(),
    });
    rerender(<GameProgressPage />);
    expect(screen.getByText('No games found')).toBeDefined();
  });

  it('renders the club selector and debounces feed text filters', () => {
    vi.useFakeTimers();
    try {
      vi.mocked(useGameProgress).mockReturnValue({
        ...baseState,
        gamedays: [{ id: 1 }] as unknown as GameProgressState['gamedays'],
        live: [{ id: 1, name: 'Today' }] as unknown as GameProgressState['live'],
        refetch: vi.fn(),
      });

      render(<GameProgressPage />);

      fireEvent.change(screen.getByLabelText('League'), { target: { value: 'Nord' } });
      fireEvent.change(screen.getByLabelText('Season'), { target: { value: '2026' } });
      fireEvent.change(screen.getByLabelText('Club'), {
        target: { value: 'augsburg-centurions' },
      });

      expect(useClubMetrics).toHaveBeenLastCalledWith('augsburg-centurions');
      expect(useGameProgress).toHaveBeenLastCalledWith({
        league: undefined,
        season: undefined,
        club: 'augsburg-centurions',
      });

      act(() => {
        vi.advanceTimersByTime(300);
      });

      expect(useGameProgress).toHaveBeenLastCalledWith({
        league: 'Nord',
        season: '2026',
        club: 'augsburg-centurions',
      });
      expect(screen.getByRole('option', { name: 'Lichtenberg Lions' })).toBeDefined();
      expect(screen.getByRole('option', { name: 'Other Club' })).toBeDefined();
    } finally {
      vi.useRealTimers();
    }
  });

  it('shows loading and unavailable options when the club list is missing', () => {
    vi.mocked(useGameProgress).mockReturnValue({
      ...baseState,
      gamedays: [{ id: 1 }] as unknown as GameProgressState['gamedays'],
      live: [{ id: 1, name: 'Today' }] as unknown as GameProgressState['live'],
      refetch: vi.fn(),
    });
    vi.mocked(useClubMetrics).mockReturnValue({
      data: null,
      loading: true,
      error: null,
    });
    const { rerender } = render(<GameProgressPage />);
    expect(screen.getByLabelText('Club')).toBeDisabled();
    expect(screen.getByRole('option', { name: 'Loading clubs...' })).toBeDefined();

    vi.mocked(useClubMetrics).mockReturnValue({
      data: null,
      loading: false,
      error: new Error('offline'),
    });
    rerender(<GameProgressPage />);
    expect(screen.getByRole('option', { name: 'No clubs available' })).toBeDefined();
  });

  it('renders the club metrics card when a club is selected', () => {
    vi.mocked(useGameProgress).mockReturnValue({
      ...baseState,
      gamedays: [{ id: 1 }] as unknown as GameProgressState['gamedays'],
      live: [{ id: 1, name: 'Today' }] as unknown as GameProgressState['live'],
      refetch: vi.fn(),
    });
    vi.mocked(useClubMetrics).mockReturnValue({
      data: {
        ...clubMetricsBase,
        club: {
          id: 1,
          name: 'SV BVB 49 e.V.',
          display_name: 'Lichtenberg Lions',
          slug: 'augsburg-centurions',
          season: { id: 2, name: '2026' },
          in_window: {
            upcoming_gamedays: [],
            live_games: 1,
            recent_results: 2,
            referee_coverage: {
              games: 3,
              required_positions: 12,
              assigned_positions: 8,
              fully_covered_games: 1,
              coverage_rate: 66.7,
              license_checked_games: 0,
              license_compliant_games: 0,
            },
          },
          season_aggregates: {
            categories: [],
            referees: 2,
            games_played: 3,
            wins: 1,
            losses: 1,
            ties: 1,
            points_scored: 21,
            points_conceded: 21,
          },
        },
      },
      loading: false,
      error: null,
    });

    render(<GameProgressPage />);

    expect(screen.getByTestId('club-metrics-card')).toHaveTextContent(
      'Lichtenberg Lions',
    );
  });

  it('shows club metrics loading and error states', () => {
    vi.mocked(useGameProgress).mockReturnValue({
      ...baseState,
      gamedays: [{ id: 1 }] as unknown as GameProgressState['gamedays'],
      live: [{ id: 1, name: 'Today' }] as unknown as GameProgressState['live'],
      refetch: vi.fn(),
    });
    vi.mocked(useClubMetrics).mockReturnValue({
      data: null,
      loading: true,
      error: null,
    });

    const { rerender } = render(<GameProgressPage />);
    expect(screen.getByTestId('club-metrics-loading')).toBeDefined();

    vi.mocked(useClubMetrics).mockReturnValue({
      data: null,
      loading: false,
      error: new Error('offline'),
    });
    rerender(<GameProgressPage />);
    expect(screen.getByTestId('club-metrics-error')).toBeDefined();
  });
});
