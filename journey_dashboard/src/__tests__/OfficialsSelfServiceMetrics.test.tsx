import '@testing-library/jest-dom/vitest';
import React from 'react';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { OfficialsSelfServiceMetrics } from '../components/OfficialsSelfServiceMetrics';
import {
  OfficialsSelfServiceStatsResponse,
  OfficialsSelfServiceWindow,
} from '../types';
import { fetchOfficialsSelfServiceStats } from '../utils/api';

vi.mock('../utils/api', () => ({
  fetchOfficialsSelfServiceStats: vi.fn(),
}));

function emptyWindow(): OfficialsSelfServiceWindow {
  return {
    sign_ins: { count: 0, officials: 0 },
    reach: 0,
    active_self_service_officials: 0,
    activation_rate: 0.0,
    reach_to_write_conversion: 0.0,
    claims: {
      unassigned: { self: 0, on_behalf: 0 },
      mapped: { self: 0, on_behalf: 0 },
    },
    assignments_added: { self: 0, on_behalf: 0 },
    external_games: {
      added_rows: { self: 0, on_behalf: 0 },
      multi_add_submissions: { self: 0, on_behalf: 0 },
      edited: { self: 0, on_behalf: 0 },
      deleted: { self: 0, on_behalf: 0 },
    },
    dffl_cleared: { self: 0, on_behalf: 0 },
    owner_handled_share: 0.0,
    on_behalf_actions: {
      login: 0,
      claim: 0,
      add_assignment: 0,
      unassign: 0,
      dffl_clear: 0,
      external_add: 0,
      external_edit: 0,
      external_delete: 0,
    },
    blocked: {
      login: {
        success: 0,
        blocked: 0,
        rate: 0.0,
        reasons: { invalid_credentials: 0, no_official: 0, moodle_unavailable: 0 },
      },
      claim: {
        success: 0,
        blocked: 0,
        rate: 0.0,
        reasons: { name_mismatch: 0, row_changed: 0 },
      },
      add_assignment: {
        success: 0,
        blocked: 0,
        rate: 0.0,
        reasons: { future_gameday: 0, already_assigned: 0, position_taken: 0 },
      },
      unassign: { success: 0, blocked: 0, rate: 0.0, reasons: {} },
      dffl_clear: {
        success: 0,
        blocked: 0,
        rate: 0.0,
        reasons: { row_changed: 0 },
      },
      external_add: { success: 0, blocked: 0, rate: 0.0, reasons: {} },
      external_edit: { success: 0, blocked: 0, rate: 0.0, reasons: {} },
      external_delete: { success: 0, blocked: 0, rate: 0.0, reasons: {} },
    },
  };
}

function emptyStats(): OfficialsSelfServiceStatsResponse {
  return {
    season: 2026,
    eligible_officials: 0,
    open_unassigned_rows: 0,
    windows: { '7': emptyWindow(), '30': emptyWindow(), '90': emptyWindow() },
  };
}

function filledStats(): OfficialsSelfServiceStatsResponse {
  const stats = emptyStats();
  stats.season = 2026;
  stats.eligible_officials = 2;
  stats.open_unassigned_rows = 3;
  const window = stats.windows['30'];
  window.sign_ins = { count: 3, officials: 2 };
  window.reach = 2;
  window.active_self_service_officials = 1;
  window.activation_rate = 50.0;
  window.reach_to_write_conversion = 50.0;
  window.claims = {
    unassigned: { self: 1, on_behalf: 0 },
    mapped: { self: 0, on_behalf: 1 },
  };
  window.assignments_added = { self: 2, on_behalf: 0 };
  window.external_games = {
    added_rows: { self: 4, on_behalf: 0 },
    multi_add_submissions: { self: 1, on_behalf: 0 },
    edited: { self: 0, on_behalf: 1 },
    deleted: { self: 1, on_behalf: 0 },
  };
  window.dffl_cleared = { self: 1, on_behalf: 0 };
  window.owner_handled_share = 75.0;
  window.on_behalf_actions.claim = 1;
  window.blocked.claim = {
    success: 2,
    blocked: 1,
    rate: 33.3,
    reasons: { name_mismatch: 1, row_changed: 0 },
  };
  const seven = stats.windows['7'];
  seven.sign_ins = { count: 4, officials: 2 };
  return stats;
}

describe('OfficialsSelfServiceMetrics', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders tabs, gauges and an honest empty state while there is no activity', async () => {
    vi.mocked(fetchOfficialsSelfServiceStats).mockResolvedValue(emptyStats());

    render(React.createElement(OfficialsSelfServiceMetrics));

    expect(await screen.findByText('Officials Self-Service')).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Last 7 Days' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Last 30 Days' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Last 90 Days' })).toBeInTheDocument();
    expect(screen.getByText(/Season 2026/)).toBeInTheDocument();
    expect(
      screen.getByText(/No officials self-service activity recorded in this window yet\./)
    ).toBeInTheDocument();
    expect(screen.queryByTestId('metric-claims')).not.toBeInTheDocument();
  });

  it('renders self and on-behalf splits, gauges and blocked reasons', async () => {
    vi.mocked(fetchOfficialsSelfServiceStats).mockResolvedValue(filledStats());

    render(React.createElement(OfficialsSelfServiceMetrics));

    expect(await screen.findByText('Officials Self-Service')).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByTestId('metric-sign-ins')).toHaveTextContent('3');
    });
    expect(screen.getByText(/2 officials/)).toBeInTheDocument();
    const claims = screen.getByTestId('metric-claims');
    expect(claims).toHaveTextContent('Unassigned');
    expect(claims).toHaveTextContent('Self 1 · On behalf 0');
    expect(claims).toHaveTextContent('Mapped');
    expect(claims).toHaveTextContent('Self 0 · On behalf 1');
    const external = screen.getByTestId('metric-external-games');
    expect(external).toHaveTextContent('Added rows');
    expect(external).toHaveTextContent('Self 4 · On behalf 0');
    expect(external).toHaveTextContent('Multi-add submissions');
    expect(external).toHaveTextContent('Self 1 · On behalf 0');
    expect(screen.getByTestId('metric-owner-share')).toHaveTextContent('75');
    const blocked = screen.getByTestId('metric-blocked');
    expect(blocked).toHaveTextContent('name_mismatch: 1');
  });

  it('switches windows from the tabs', async () => {
    vi.mocked(fetchOfficialsSelfServiceStats).mockResolvedValue(filledStats());

    render(React.createElement(OfficialsSelfServiceMetrics));
    await waitFor(() => {
      expect(screen.getByTestId('metric-sign-ins')).toHaveTextContent('3');
    });

    fireEvent.click(screen.getByRole('tab', { name: 'Last 7 Days' }));
    expect(screen.getByTestId('metric-sign-ins')).toHaveTextContent('4');
    expect(screen.getByRole('tab', { name: 'Last 7 Days' })).toHaveAttribute(
      'aria-selected',
      'true'
    );
  });

  it('does not update state after unmounting while the request resolves', async () => {
    let resolveRequest: (value: ReturnType<typeof emptyStats>) => void = () => {};
    vi.mocked(fetchOfficialsSelfServiceStats).mockReturnValue(
      new Promise((resolve) => {
        resolveRequest = resolve;
      })
    );

    const { unmount } = render(React.createElement(OfficialsSelfServiceMetrics));
    unmount();
    resolveRequest(emptyStats());
    await Promise.resolve();
    await Promise.resolve();

    expect(fetchOfficialsSelfServiceStats).toHaveBeenCalled();
  });

  it('does not update state after unmounting while the request rejects', async () => {
    const error = vi.spyOn(console, 'error').mockImplementation(() => {});
    let rejectRequest: (reason?: unknown) => void = () => {};
    vi.mocked(fetchOfficialsSelfServiceStats).mockReturnValue(
      new Promise((_resolve, reject) => {
        rejectRequest = reject;
      })
    );

    const { unmount } = render(React.createElement(OfficialsSelfServiceMetrics));
    unmount();
    rejectRequest(new Error('offline'));
    await Promise.resolve();
    await Promise.resolve();

    expect(error).toHaveBeenCalled();
    error.mockRestore();
  });

  it('falls back to an available window when the active one is missing', async () => {
    const stats = emptyStats();
    delete (stats.windows as Record<string, unknown>)['30'];
    vi.mocked(fetchOfficialsSelfServiceStats).mockResolvedValue(stats);

    render(React.createElement(OfficialsSelfServiceMetrics));

    expect(
      await screen.findByTestId('officials-empty-state')
    ).toBeInTheDocument();
  });

  it('shows a message when no requested windows are available', async () => {
    const stats = emptyStats();
    stats.windows = { '90': emptyWindow() };
    vi.mocked(fetchOfficialsSelfServiceStats).mockResolvedValue(stats);

    render(React.createElement(OfficialsSelfServiceMetrics));

    expect(
      await screen.findByText('No officials self-service windows available.')
    ).toBeInTheDocument();
  });

  it('falls back to a raw action key for an unknown action label', async () => {
    const stats = filledStats();
    stats.windows['30'].on_behalf_actions.custom_action = 1;
    stats.windows['30'].blocked.custom_action = {
      success: 0,
      blocked: 0,
      rate: 0,
      reasons: {},
    };
    vi.mocked(fetchOfficialsSelfServiceStats).mockResolvedValue(stats);

    render(React.createElement(OfficialsSelfServiceMetrics));

    await waitFor(() => {
      expect(screen.getByTestId('metric-sign-ins')).toHaveTextContent('3');
    });
    expect(screen.getAllByText('custom_action')).toHaveLength(2);
  });

  it('shows an error when the request fails', async () => {
    const error = vi.spyOn(console, 'error').mockImplementation(() => {});
    vi.mocked(fetchOfficialsSelfServiceStats).mockRejectedValue(new Error('offline'));

    render(React.createElement(OfficialsSelfServiceMetrics));

    expect(
      await screen.findByText('Unable to load officials self-service metrics.')
    ).toBeInTheDocument();
    error.mockRestore();
  });
});
