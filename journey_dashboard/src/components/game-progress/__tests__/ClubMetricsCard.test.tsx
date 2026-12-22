import '@testing-library/jest-dom/vitest';
import { act, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import i18n from '../../../i18n/testConfig';
import ClubMetricsCard from '../ClubMetricsCard';
import type { ClubMetricsResponse } from '../../../types/progressTypes';

function response(overrides: Partial<ClubMetricsResponse> = {}): ClubMetricsResponse {
  return {
    window: { start: '2026-12-15', end: '2027-01-05' },
    clubs: [{ id: 1, name: 'SV BVB 49 e.V.', display_name: 'Lichtenberg Lions', slug: 'augsburg-centurions' }],
    club: {
      id: 1,
      name: 'SV BVB 49 e.V.',
      display_name: 'Lichtenberg Lions',
      slug: 'augsburg-centurions',
      season: { id: 2, name: '2026' },
      in_window: {
        upcoming_gamedays: [
          {
            id: 5,
            name: 'Heimspieltag',
            date: '2026-12-20',
            start: '10:00:00',
            league: 3,
            league_display: 'Liga Nord',
            season: 2,
            season_display: '2026',
          },
        ],
        live_games: 2,
        recent_results: 4,
        referee_coverage: {
          games: 6,
          required_positions: 24,
          assigned_positions: 18,
          fully_covered_games: 3,
          coverage_rate: 75,
          license_checked_games: 4,
          license_compliant_games: 3,
        },
      },
      season_aggregates: {
        categories: [
          { key: 'adults', teams: 2, players: 25, sideline: 3 },
          { key: 'women', teams: 1, players: 12, sideline: 1 },
          { key: 'youth', teams: 3, players: 30, sideline: 4 },
        ],
        referees: 5,
        games_played: 8,
        wins: 5,
        losses: 2,
        ties: 1,
        points_scored: 140,
        points_conceded: 90,
      },
    },
    ...overrides,
  };
}

afterEach(async () => {
  await i18n.changeLanguage('en');
});

describe('ClubMetricsCard', () => {
  it('shows a loading state while the request is in flight', () => {
    render(<ClubMetricsCard data={null} loading={true} error={null} />);
    expect(screen.getByTestId('club-metrics-loading')).toBeInTheDocument();
  });

  it('keeps the existing card visible while a refetch is loading', () => {
    render(<ClubMetricsCard data={response()} loading={true} error={null} />);
    expect(screen.getByTestId('club-metrics-card')).toHaveTextContent(
      'Lichtenberg Lions',
    );
    expect(screen.queryByTestId('club-metrics-loading')).not.toBeInTheDocument();
  });

  it('shows an error state with role alert', () => {
    render(
      <ClubMetricsCard data={null} loading={false} error={new Error('offline')} />,
    );
    expect(screen.getByTestId('club-metrics-error')).toHaveAttribute('role', 'alert');
  });

  it('shows an honest empty state when no clubs exist', () => {
    render(
      <ClubMetricsCard
        data={{ window: { start: '2026-12-15', end: '2027-01-05' }, clubs: [], club: null }}
        loading={false}
        error={null}
      />,
    );
    expect(screen.getByTestId('club-metrics-empty')).toBeInTheDocument();
  });

  it('prompts to select a club when none is selected', () => {
    render(
      <ClubMetricsCard
        data={response({ club: null })}
        loading={false}
        error={null}
      />,
    );
    expect(screen.getByTestId('club-metrics-select')).toBeInTheDocument();
  });

  it('renders the in-window metrics and season aggregates', () => {
    render(<ClubMetricsCard data={response()} loading={false} error={null} />);

    expect(screen.getByTestId('club-metrics-card')).toHaveTextContent(
      'Lichtenberg Lions',
    );
    expect(screen.getByTestId('club-metrics-season')).toHaveTextContent('Season 2026');
    expect(screen.getByTestId('club-metrics-upcoming')).toHaveTextContent('Heimspieltag');
    expect(screen.getByTestId('club-metrics-live')).toHaveTextContent('2');
    expect(screen.getByTestId('club-metrics-recent')).toHaveTextContent('4');
    expect(screen.getByTestId('club-metrics-coverage')).toHaveTextContent(
      '18 / 24 required positions',
    );
    expect(screen.getByTestId('club-metrics-coverage')).toHaveTextContent(
      'Fully covered: 3 of 6',
    );
    expect(screen.getByTestId('club-metrics-coverage')).toHaveTextContent(
      'Coverage 75%',
    );
    expect(screen.getByTestId('club-metrics-coverage')).toHaveTextContent(
      'License check: 3 of 4 games compliant',
    );
    expect(screen.getByTestId('club-metrics-category-adults')).toHaveTextContent('25');
    expect(screen.getByTestId('club-metrics-category-women')).toHaveTextContent('12');
    expect(screen.getByTestId('club-metrics-referees')).toHaveTextContent('5');
    expect(screen.getByTestId('club-metrics-games')).toHaveTextContent('8');
    expect(screen.getByTestId('club-metrics-wins')).toHaveTextContent('5');
    expect(screen.getByTestId('club-metrics-losses')).toHaveTextContent('2');
    expect(screen.getByTestId('club-metrics-ties')).toHaveTextContent('1');
    expect(screen.getByTestId('club-metrics-points')).toHaveTextContent('140');
    expect(screen.getByTestId('club-metrics-points')).toHaveTextContent('90');
  });

  it('falls back to the legal club name when display_name is empty', () => {
    const data = response();
    if (data.club) {
      data.club.display_name = '';
    }
    render(<ClubMetricsCard data={data} loading={false} error={null} />);
    expect(screen.getByTestId('club-metrics-card')).toHaveTextContent(
      'SV BVB 49 e.V.',
    );
  });

  it('renders the no-season and empty upcoming states', () => {
    const data = response();
    if (data.club) {
      data.club.season = null;
      data.club.in_window.upcoming_gamedays = [];
    }
    render(<ClubMetricsCard data={data} loading={false} error={null} />);

    expect(screen.getByTestId('club-metrics-season')).toHaveTextContent(
      'No season found.',
    );
    expect(screen.getByTestId('club-metrics-upcoming')).toHaveTextContent(
      'No upcoming gamedays at the venue.',
    );
  });

  it('renders German by default and switches to English', async () => {
    await act(async () => {
      await i18n.changeLanguage('de');
    });
    render(<ClubMetricsCard data={response()} loading={false} error={null} />);
    expect(screen.getByText('21-Tage-Fenster')).toBeInTheDocument();
    expect(screen.getByTestId('club-metrics-live')).toHaveTextContent('Spiele live');

    await act(async () => {
      await i18n.changeLanguage('en');
    });
    expect(screen.getByText('21-day window')).toBeInTheDocument();
    expect(screen.getByTestId('club-metrics-live')).toHaveTextContent('Live games');
  });
});
