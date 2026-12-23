import { describe, it, expect, vi, beforeEach } from 'vitest';
import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import '@testing-library/jest-dom/vitest';

import i18n from '../../i18n/testConfig';
import { ClubManagementMetrics } from '../ClubManagementMetrics';
import type { ClubManagementStatsResponse } from '../../types';
import { fetchClubManagementStats } from '../../utils/api';

vi.mock('../../utils/api', () => ({
  fetchClubManagementStats: vi.fn(),
}));

const mockFetch = vi.mocked(fetchClubManagementStats);

const windowStats = (overrides: Partial<ClubManagementStatsResponse['windows']['30']> = {}) => ({
  activity: {
    profile_updates: 2,
    team_created: 3,
    team_renamed: 4,
    team_moved: 5,
    referee_reassignments: 6,
    sg_membership_changes: 7,
  },
  leave_rename: {
    submitted: 8,
    pending: 1,
    approved: 4,
    rejected: 3,
    decided: 7,
    approval_rate: 57.1,
    median_decision_hours: 2.5,
    with_new_club: 2,
    club_changes: 5,
    renames: 6,
  },
  ...overrides,
});

const mockData: ClubManagementStatsResponse = {
  clubs: {
    total: 20,
    with_teams: 18,
    with_logo: 12,
    with_contact: 10,
    with_address: 9,
    with_venue_address: 15,
    with_coordinates: 13,
    missing_venue: 5,
    missing_coordinates: 2,
  },
  teams: {
    total: 30,
    with_club: 28,
    sg: 2,
    without_single_club: 2,
    with_category: 21,
    single_team_clubs: 6,
  },
  windows: {
    '7': windowStats({
      activity: {
        profile_updates: 1,
        team_created: 1,
        team_renamed: 0,
        team_moved: 0,
        referee_reassignments: 0,
        sg_membership_changes: 0,
      },
      leave_rename: {
        submitted: 2,
        pending: 0,
        approved: 1,
        rejected: 1,
        decided: 2,
        approval_rate: 50,
        median_decision_hours: 1.5,
        with_new_club: 0,
        club_changes: 1,
        renames: 1,
      },
    }),
    '30': windowStats(),
    '90': windowStats(),
  },
  pending_backlog: {
    total: 4,
    older_than_7_days: 2,
    older_than_30_days: 1,
    oldest_days: 42.5,
  },
};

describe('ClubManagementMetrics', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders the loading state first and then the metrics', async () => {
    expect(i18n.language).toBe('en');
    mockFetch.mockResolvedValue(mockData);
    render(React.createElement(ClubManagementMetrics));

    expect(screen.getByTestId('club-management-loading')).toHaveTextContent(
      'Loading club management metrics...'
    );
    expect(await screen.findByTestId('club-management')).toBeInTheDocument();
    expect(screen.getByTestId('clubs-total')).toHaveTextContent('20');
    expect(screen.getByTestId('clubs-missingCoordinates')).toHaveTextContent('2');
    expect(screen.getByTestId('teams-singleTeamClubs')).toHaveTextContent('6');
    expect(screen.getByTestId('backlog-oldestDays')).toHaveTextContent('42.5');
    expect(screen.getByTestId('activity-teamCreated')).toHaveTextContent('3');
    expect(screen.getByTestId('lr-approvalRate')).toHaveTextContent('57.1%');
    expect(screen.getByTestId('lr-median')).toHaveTextContent('2.5');
    expect(screen.queryByTestId('club-management-empty')).not.toBeInTheDocument();
  });

  it('switches the active window when a tab is clicked', async () => {
    mockFetch.mockResolvedValue(mockData);
    render(React.createElement(ClubManagementMetrics));
    await screen.findByTestId('club-management');

    const tab7 = screen.getByRole('tab', { name: 'Last 7 Days' });
    const tab30 = screen.getByRole('tab', { name: 'Last 30 Days' });
    expect(tab30).toHaveAttribute('aria-selected', 'true');

    fireEvent.click(tab7);
    expect(tab7).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByTestId('activity-profileUpdates')).toHaveTextContent('1');
    expect(screen.getByTestId('lr-approvalRate')).toHaveTextContent('50.0%');
  });

  it('shows the empty-activity hint and unavailable values', async () => {
    const emptyData: ClubManagementStatsResponse = {
      ...mockData,
      windows: {
        '30': {
          activity: {
            profile_updates: 0,
            team_created: 0,
            team_renamed: 0,
            team_moved: 0,
            referee_reassignments: 0,
            sg_membership_changes: 0,
          },
          leave_rename: {
            submitted: 0,
            pending: 0,
            approved: 0,
            rejected: 0,
            decided: 0,
            approval_rate: 0,
            median_decision_hours: null,
            with_new_club: 0,
            club_changes: 0,
            renames: 0,
          },
        },
      },
      pending_backlog: {
        total: 0,
        older_than_7_days: 0,
        older_than_30_days: 0,
        oldest_days: null,
      },
    };
    mockFetch.mockResolvedValue(emptyData);
    render(React.createElement(ClubManagementMetrics));
    await screen.findByTestId('club-management');

    expect(screen.getByTestId('club-management-empty')).toBeInTheDocument();
    expect(screen.getByTestId('lr-median')).toHaveTextContent('—');
    expect(screen.getByTestId('backlog-oldestDays')).toHaveTextContent('—');
  });

  it('uses the first available window when the default tab is absent', async () => {
    mockFetch.mockResolvedValue({
      ...mockData,
      windows: { '90': mockData.windows['90'] },
    });
    render(React.createElement(ClubManagementMetrics));
    expect(await screen.findByTestId('club-management')).toBeInTheDocument();
    expect(screen.getByTestId('clubs-total')).toHaveTextContent('20');
  });

  it('shows the no-windows state for an empty window map', async () => {
    mockFetch.mockResolvedValue({ ...mockData, windows: {} });
    render(React.createElement(ClubManagementMetrics));
    expect(await screen.findByTestId('club-management-no-windows')).toBeInTheDocument();
  });

  it('shows the error state when loading fails', async () => {
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {});
    mockFetch.mockRejectedValue(new Error('boom'));
    render(React.createElement(ClubManagementMetrics));
    expect(await screen.findByTestId('club-management-error')).toHaveTextContent(
      'Unable to load club management metrics.'
    );
    consoleError.mockRestore();
  });

  it('shows the error state when the API resolves without data', async () => {
    mockFetch.mockResolvedValue(undefined as unknown as ClubManagementStatsResponse);
    render(React.createElement(ClubManagementMetrics));
    await waitFor(() => {
      expect(screen.getByTestId('club-management-error')).toBeInTheDocument();
    });
  });

  it('ignores a completed request after unmount', async () => {
    let resolveRequest: (value: ClubManagementStatsResponse) => void = () => {};
    mockFetch.mockImplementation(
      () =>
        new Promise<ClubManagementStatsResponse>((resolve) => {
          resolveRequest = resolve;
        })
    );
    const { unmount } = render(React.createElement(ClubManagementMetrics));
    unmount();
    resolveRequest(mockData);
    await Promise.resolve();
    await Promise.resolve();
  });

  it('ignores a failed request after unmount', async () => {
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {});
    let rejectRequest: (reason?: unknown) => void = () => {};
    mockFetch.mockImplementation(
      () =>
        new Promise<ClubManagementStatsResponse>((_resolve, reject) => {
          rejectRequest = reject;
        })
    );
    const { unmount } = render(React.createElement(ClubManagementMetrics));
    unmount();
    rejectRequest(new Error('offline'));
    await Promise.resolve();
    await Promise.resolve();
    consoleError.mockRestore();
  });
});
