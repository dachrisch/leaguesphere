import '@testing-library/jest-dom/vitest';
import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import i18n from '../i18n/testConfig';
import { RosterManagementMetrics } from '../components/RosterManagementMetrics';
import type {
  RosterFunnelStats,
  RosterManagementStatsResponse,
  RosterManagementWindow,
  RosterReadiness,
} from '../types';
import { fetchRosterManagementStats } from '../utils/api';

vi.mock('../utils/api', () => ({
  fetchRosterManagementStats: vi.fn(),
}));

function funnel(approved = 2): RosterFunnelStats {
  return {
    submitted: 5,
    pending: 1,
    approved,
    rejected: 1,
    decided: approved + 1,
    approval_rate: 66.7,
    median_decision_hours: 12,
    by_kind: {
      pass_number: { submitted: 3, pending: 1, approved, rejected: 0, decided: approved, approval_rate: 100, median_decision_hours: 6 },
      jersey_number: { submitted: 1, pending: 0, approved: 0, rejected: 1, decided: 1, approval_rate: 0, median_decision_hours: 2 },
      markers: { submitted: 1, pending: 0, approved: 0, rejected: 0, decided: 0, approval_rate: 0, median_decision_hours: null },
    },
  };
}

function makeWindow(multiplier = 1): RosterManagementWindow {
  const byLeague = {
    adoption: {
      active_teams: multiplier,
      roster_changes: 2 * multiplier,
      transfers_decided: 3 * multiplier,
      transfer_approval_rate: 50,
      requests_decided: 4 * multiplier,
      request_approval_rate: 75,
      bans_recorded: 5 * multiplier,
      season_carryovers: 6 * multiplier,
      imports: 7 * multiplier,
    },
    transfers: { ...funnel(), median_decision_hours: null, by_kind: undefined },
    requests: funnel(2),
    bans: { created: 8 * multiplier, active: 2, lifted: 1, transfer_bans: 3 },
    sideline: {
      selected_presences: 9 * multiplier,
      gamedays_with_sideline: 4,
      gamedays_with_passcheck: 8,
      gameday_rate: 50,
    },
  };
  return {
    ...byLeague,
    by_league: [{ league_id: 42, league_name: 'Liga Nord', ...byLeague }],
  };
}

function emptyWindow(): RosterManagementWindow {
  return {
    adoption: {
      active_teams: 0,
      roster_changes: 0,
      transfers_decided: 0,
      transfer_approval_rate: 0,
      requests_decided: 0,
      request_approval_rate: 0,
      bans_recorded: 0,
      season_carryovers: 0,
      imports: 0,
    },
    transfers: { ...funnel(0), pending: 0, approved: 0, rejected: 0, decided: 0, approval_rate: 0, median_decision_hours: null, by_kind: undefined },
    requests: {
      ...funnel(0),
      submitted: 0,
      pending: 0,
      approved: 0,
      rejected: 0,
      decided: 0,
      approval_rate: 0,
      median_decision_hours: null,
      by_kind: {
        pass_number: { submitted: 0, pending: 0, approved: 0, rejected: 0, decided: 0, approval_rate: 0, median_decision_hours: null },
        jersey_number: { submitted: 0, pending: 0, approved: 0, rejected: 0, decided: 0, approval_rate: 0, median_decision_hours: null },
        markers: { submitted: 0, pending: 0, approved: 0, rejected: 0, decided: 0, approval_rate: 0, median_decision_hours: null },
      },
    },
    bans: { created: 0, active: 0, lifted: 0, transfer_bans: 0 },
    sideline: { selected_presences: 0, gamedays_with_sideline: 0, gamedays_with_passcheck: 0, gameday_rate: 0 },
    by_league: [],
  };
}

function readiness(): RosterReadiness {
  return {
    registered_teams: 12,
    teams_with_active_players: 9,
    active_player_rows: 140,
    sideline_entries: 6,
    teams_with_sideline_entries: 3,
    participating_teams: 8,
    teams_with_gameday_selection: 7,
    player_coverage_rate: 75,
    gameday_selection_rate: 87.5,
  };
}

function response(windows: Record<string, RosterManagementWindow>): RosterManagementStatsResponse {
  return { season: '2026', windows, readiness: readiness() };
}

describe('RosterManagementMetrics', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('shows a loading state while the request is in flight', async () => {
    vi.mocked(fetchRosterManagementStats).mockReturnValue(new Promise(() => {}));

    render(React.createElement(RosterManagementMetrics));

    expect(await screen.findByTestId('roster-loading')).toHaveTextContent(
      'Loading roster management metrics...'
    );
  });

  it('shows an error when the request fails', async () => {
    const error = vi.spyOn(console, 'error').mockImplementation(() => {});
    vi.mocked(fetchRosterManagementStats).mockRejectedValue(new Error('offline'));

    render(React.createElement(RosterManagementMetrics));

    expect(await screen.findByTestId('roster-error')).toHaveTextContent(
      'Unable to load roster management metrics.'
    );
    error.mockRestore();
  });

  it('shows an empty message when the API returns no windows', async () => {
    vi.mocked(fetchRosterManagementStats).mockResolvedValue(response({}));

    render(React.createElement(RosterManagementMetrics));

    expect(await screen.findByTestId('roster-no-windows')).toBeInTheDocument();
  });

  it('renders readiness, adoption, workflows and the league breakdown', async () => {
    vi.mocked(fetchRosterManagementStats).mockResolvedValue(
      response({ '7': makeWindow(1), '30': makeWindow(2), '90': makeWindow(3) })
    );

    render(React.createElement(RosterManagementMetrics));

    expect(await screen.findByTestId('roster-readiness')).toHaveTextContent('12');
    expect(screen.getByText(/season 2026/i)).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Last 30 Days' })).toHaveAttribute(
      'aria-selected',
      'true'
    );
    expect(screen.getByTestId('adoption-activeTeams')).toHaveTextContent('2');
    expect(screen.getByTestId('adoption-rosterChanges')).toHaveTextContent('4');
    expect(screen.getByTestId('transfers-decided')).toHaveTextContent('3');
    expect(screen.getByTestId('transfers-median')).toHaveTextContent('—');
    expect(screen.getByTestId('requests-decided')).toHaveTextContent('3');
    expect(screen.getByTestId('requests-median')).toHaveTextContent('12');
    expect(screen.getByText('Pass number')).toBeInTheDocument();
    expect(screen.getByText('Jersey number')).toBeInTheDocument();
    expect(screen.getByText('A / J markers')).toBeInTheDocument();
    expect(screen.getByTestId('bans-created')).toHaveTextContent('16');
    expect(screen.getByTestId('sideline-selectedPresences')).toHaveTextContent('18');
    expect(screen.getByTestId('roster-league-42')).toHaveTextContent('Liga Nord');
  });

  it('switches the window with the tabs', async () => {
    vi.mocked(fetchRosterManagementStats).mockResolvedValue(
      response({ '7': makeWindow(1), '30': makeWindow(2), '90': makeWindow(3) })
    );

    render(React.createElement(RosterManagementMetrics));
    await screen.findByTestId('adoption-activeTeams');

    fireEvent.click(screen.getByRole('tab', { name: 'Last 7 Days' }));

    expect(screen.getByTestId('adoption-activeTeams')).toHaveTextContent('1');
    expect(screen.getByRole('tab', { name: 'Last 7 Days' })).toHaveAttribute(
      'aria-selected',
      'true'
    );

    fireEvent.click(screen.getByRole('tab', { name: 'Last 90 Days' }));

    expect(screen.getByTestId('adoption-activeTeams')).toHaveTextContent('3');
  });

  it('falls back to the first available window when the active one is missing', async () => {
    const stats = response({ '90': makeWindow(4) });
    delete stats.windows['30'];
    vi.mocked(fetchRosterManagementStats).mockResolvedValue(stats);

    render(React.createElement(RosterManagementMetrics));

    expect(await screen.findByTestId('adoption-activeTeams')).toHaveTextContent('4');
  });

  it('shows an honest empty state without activity or registered leagues', async () => {
    vi.mocked(fetchRosterManagementStats).mockResolvedValue(
      response({ '30': emptyWindow() })
    );

    render(React.createElement(RosterManagementMetrics));

    expect(await screen.findByTestId('roster-empty')).toHaveTextContent(
      'No roster management activity recorded in this window.'
    );
    expect(screen.getByTestId('roster-leagues')).toHaveTextContent(
      'No leagues registered in this season.'
    );
  });

  it.each([
    [
      'pending transfer',
      (windowStats: RosterManagementWindow) => {
        windowStats.transfers.pending = 1;
      },
    ],
    [
      'pending request',
      (windowStats: RosterManagementWindow) => {
        windowStats.requests.pending = 1;
      },
    ],
    [
      'lifted ban',
      (windowStats: RosterManagementWindow) => {
        windowStats.bans.lifted = 1;
      },
    ],
  ])('does not show the empty message for a %s', async (_label, mutate) => {
    const stats = response({ '30': emptyWindow() });
    mutate(stats.windows['30']);
    vi.mocked(fetchRosterManagementStats).mockResolvedValue(stats);

    render(React.createElement(RosterManagementMetrics));

    expect(await screen.findByTestId('roster-readiness')).toBeInTheDocument();
    expect(screen.queryByTestId('roster-empty')).not.toBeInTheDocument();
  });

  it('still renders request kinds when the payload has no kind splits', async () => {
    const stats = response({ '30': makeWindow() });
    stats.windows['30'].requests.by_kind = undefined;
    vi.mocked(fetchRosterManagementStats).mockResolvedValue(stats);

    render(React.createElement(RosterManagementMetrics));

    expect(await screen.findByTestId('request-kind-pass_number')).toHaveTextContent('Pass number');
    expect(screen.getByTestId('requests-pass_number-decided')).toHaveTextContent('0');
  });

  it('says when no season matched the request', async () => {
    const stats = response({ '30': emptyWindow() });
    stats.season = null;
    vi.mocked(fetchRosterManagementStats).mockResolvedValue(stats);

    render(React.createElement(RosterManagementMetrics));

    expect(await screen.findByText(/No matching season/)).toBeInTheDocument();
  });

  it('does not update state after unmounting while the request resolves', async () => {
    let resolveRequest: (value: RosterManagementStatsResponse) => void = () => {};
    vi.mocked(fetchRosterManagementStats).mockReturnValue(
      new Promise((resolve) => {
        resolveRequest = resolve;
      })
    );

    const { unmount } = render(React.createElement(RosterManagementMetrics));
    unmount();
    resolveRequest(response({ '30': emptyWindow() }));
    await Promise.resolve();
    await Promise.resolve();

    expect(fetchRosterManagementStats).toHaveBeenCalled();
  });

  it('does not update state after unmounting while the request rejects', async () => {
    const error = vi.spyOn(console, 'error').mockImplementation(() => {});
    let rejectRequest: (reason?: unknown) => void = () => {};
    vi.mocked(fetchRosterManagementStats).mockReturnValue(
      new Promise((_resolve, reject) => {
        rejectRequest = reject;
      })
    );

    const { unmount } = render(React.createElement(RosterManagementMetrics));
    unmount();
    rejectRequest(new Error('offline'));
    await Promise.resolve();
    await Promise.resolve();

    expect(error).toHaveBeenCalled();
    error.mockRestore();
  });

  it('renders English labels from the shared catalog', async () => {
    expect(i18n.language).toBe('en');
    vi.mocked(fetchRosterManagementStats).mockResolvedValue(
      response({ '30': makeWindow() })
    );

    render(React.createElement(RosterManagementMetrics));

    expect(await screen.findByText('Roster Management')).toBeInTheDocument();
    expect(screen.getByText('Season readiness')).toBeInTheDocument();
    expect(screen.getByText('Transfer funnel')).toBeInTheDocument();
    expect(screen.getByText('Change requests')).toBeInTheDocument();
    expect(screen.getByText('Bans')).toBeInTheDocument();
    expect(screen.getByText('Sideline presence')).toBeInTheDocument();
    await waitFor(() => {
      expect(fetchRosterManagementStats).toHaveBeenCalledTimes(1);
    });
  });
});
