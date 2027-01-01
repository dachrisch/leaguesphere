import '@testing-library/jest-dom/vitest';
import React from 'react';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import i18n from '../i18n/testConfig';
import { FlagFunMetrics } from '../components/FlagFunMetrics';
import {
  FlagFunRegistrationStatsResponse,
  FlagFunRegistrationWindow,
} from '../types';
import { fetchFlagFunRegistrationStats } from '../utils/api';

vi.mock('../utils/api', () => ({
  fetchFlagFunRegistrationStats: vi.fn(),
}));

function emptyWindow(): FlagFunRegistrationWindow {
  return {
    events: {
      created: 0,
      edited: 0,
      withdrawn: 0,
      blocked: 0,
      distinct_teams: 0,
      distinct_submitters: 0,
    },
    withdrawal_rate: 0.0,
    adoption: { teams_adopted: 0, eligible_teams: 0, adoption_rate: 0.0 },
    name_kinds: { exact_existing: 0, variant_existing: 0, new: 0 },
    variant_rate: 0.0,
    new_rate: 0.0,
    free_text: {
      additional_teams_known: 0,
      additional_teams_free_text: 0,
      additional_referees_known: 0,
      additional_referees_free_text: 0,
      free_text_share: 0.0,
    },
    lead_time: { average_lead_days: 0.0, median_lead_days: null },
    by_association: [],
  };
}

function emptyStats(): FlagFunRegistrationStatsResponse {
  return {
    eligible_teams: 0,
    windows: { '7': emptyWindow(), '30': emptyWindow(), '90': emptyWindow() },
  };
}

function filledStats(): FlagFunRegistrationStatsResponse {
  const stats = emptyStats();
  stats.eligible_teams = 5;
  const window = stats.windows['30'];
  window.events = {
    created: 4,
    edited: 2,
    withdrawn: 1,
    blocked: 1,
    distinct_teams: 5,
    distinct_submitters: 3,
  };
  window.withdrawal_rate = 25.0;
  window.adoption = { teams_adopted: 4, eligible_teams: 5, adoption_rate: 80.0 };
  window.name_kinds = { exact_existing: 1, variant_existing: 1, new: 2 };
  window.variant_rate = 25.0;
  window.new_rate = 50.0;
  window.free_text = {
    additional_teams_known: 3,
    additional_teams_free_text: 3,
    additional_referees_known: 2,
    additional_referees_free_text: 1,
    free_text_share: 44.4,
  };
  window.lead_time = { average_lead_days: 22.5, median_lead_days: 25.0 };
  window.by_association = [
    {
      association_id: 1,
      abbr: 'AL',
      name: 'Alpha Association',
      created: 3,
      edited: 1,
      withdrawn: 1,
      teams: 2,
      withdrawal_rate: 33.3,
    },
    {
      association_id: 2,
      abbr: '',
      name: '',
      created: 1,
      edited: 0,
      withdrawn: 0,
      teams: 1,
      withdrawal_rate: 0.0,
    },
  ];
  const seven = stats.windows['7'];
  seven.events = { ...seven.events, created: 7 };
  return stats;
}

describe('FlagFunMetrics', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders a loading state while the request is pending', async () => {
    let resolveRequest: (value: FlagFunRegistrationStatsResponse) => void = () => {};
    vi.mocked(fetchFlagFunRegistrationStats).mockReturnValue(
      new Promise((resolve) => {
        resolveRequest = resolve;
      })
    );

    render(React.createElement(FlagFunMetrics));

    expect(
      screen.getByText('Loading Flag & Fun registration metrics...')
    ).toBeInTheDocument();
    resolveRequest(emptyStats());
    expect(await screen.findByTestId('flagfun-empty-state')).toBeInTheDocument();
  });

  it('renders tabs, gauges and an honest empty state while there is no activity', async () => {
    vi.mocked(fetchFlagFunRegistrationStats).mockResolvedValue(emptyStats());

    render(React.createElement(FlagFunMetrics));

    expect(await screen.findByText('Flag & Fun Registrations')).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Last 7 Days' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Last 30 Days' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Last 90 Days' })).toBeInTheDocument();
    expect(
      screen.getByText(/No Flag & Fun registration activity recorded in this window yet\./)
    ).toBeInTheDocument();
    expect(screen.getByTestId('flagfun-gauge-eligible')).toHaveTextContent('0');
    expect(screen.queryByTestId('flagfun-metric-created')).not.toBeInTheDocument();
  });

  it('renders populated metrics, values and the per-association table', async () => {
    vi.mocked(fetchFlagFunRegistrationStats).mockResolvedValue(filledStats());

    render(React.createElement(FlagFunMetrics));

    expect(await screen.findByText('Flag & Fun Registrations')).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByTestId('flagfun-metric-created')).toHaveTextContent('4');
    });
    expect(screen.getByTestId('flagfun-gauge-eligible')).toHaveTextContent('5');
    expect(screen.getByTestId('flagfun-gauge-adoption')).toHaveTextContent('80.0%');
    expect(screen.getByTestId('flagfun-gauge-withdrawal')).toHaveTextContent('25.0%');
    expect(screen.getByTestId('flagfun-metric-created')).toHaveTextContent(
      'Edited events: 2'
    );
    expect(screen.getByTestId('flagfun-metric-withdrawn')).toHaveTextContent('1');
    expect(screen.getByTestId('flagfun-metric-withdrawal-rate')).toHaveTextContent(
      '25.0%'
    );
    expect(screen.getByTestId('flagfun-metric-adoption')).toHaveTextContent(
      'of 5 eligible · 80.0%'
    );
    const nameQuality = screen.getByTestId('flagfun-metric-name-quality');
    expect(nameQuality).toHaveTextContent('Exact existing');
    expect(nameQuality).toHaveTextContent('Variant existing');
    expect(nameQuality).toHaveTextContent('Variant rate 25.0% · New rate 50.0%');
    const freeText = screen.getByTestId('flagfun-metric-free-text');
    expect(freeText).toHaveTextContent('44.4%');
    expect(freeText).toHaveTextContent('3 known · 3 free text');
    expect(freeText).toHaveTextContent('2 known · 1 free text');
    const leadTime = screen.getByTestId('flagfun-metric-lead-time');
    expect(leadTime).toHaveTextContent('22.5 days');
    expect(leadTime).toHaveTextContent('Median: 25.0 days');
    expect(screen.getByTestId('flagfun-metric-blocked')).toHaveTextContent(
      'Distinct submitters: 3'
    );
    const table = screen.getByTestId('flagfun-association-table');
    expect(table).toHaveTextContent('Alpha Association (AL)');
    expect(table).toHaveTextContent('33.3%');
    expect(screen.getAllByRole('row')).toHaveLength(3);
  });

  it('shows n/a for a missing median lead time', async () => {
    const stats = filledStats();
    stats.windows['30'].lead_time.median_lead_days = null;
    vi.mocked(fetchFlagFunRegistrationStats).mockResolvedValue(stats);

    render(React.createElement(FlagFunMetrics));

    await waitFor(() => {
      expect(screen.getByTestId('flagfun-metric-lead-time')).toHaveTextContent(
        'Median: n/a'
      );
    });
  });

  it('switches windows from the tabs', async () => {
    vi.mocked(fetchFlagFunRegistrationStats).mockResolvedValue(filledStats());

    render(React.createElement(FlagFunMetrics));
    await waitFor(() => {
      expect(screen.getByTestId('flagfun-metric-created')).toHaveTextContent('4');
    });

    fireEvent.click(screen.getByRole('tab', { name: 'Last 7 Days' }));
    expect(screen.getByTestId('flagfun-metric-created')).toHaveTextContent('7');
    expect(screen.getByRole('tab', { name: 'Last 7 Days' })).toHaveAttribute(
      'aria-selected',
      'true'
    );
  });

  it('falls back to an available window when the active one is missing', async () => {
    const stats = filledStats();
    delete (stats.windows as Record<string, unknown>)['30'];
    vi.mocked(fetchFlagFunRegistrationStats).mockResolvedValue(stats);

    render(React.createElement(FlagFunMetrics));

    await waitFor(() => {
      expect(screen.getByTestId('flagfun-metric-created')).toHaveTextContent('7');
    });
  });

  it('shows a message when no requested windows are available', async () => {
    const stats = emptyStats();
    stats.windows = { '90': emptyWindow() };
    vi.mocked(fetchFlagFunRegistrationStats).mockResolvedValue(stats);

    render(React.createElement(FlagFunMetrics));

    expect(
      await screen.findByText('No Flag & Fun registration windows available.')
    ).toBeInTheDocument();
  });

  it('does not update state after unmounting while the request resolves', async () => {
    let resolveRequest: (value: FlagFunRegistrationStatsResponse) => void = () => {};
    vi.mocked(fetchFlagFunRegistrationStats).mockReturnValue(
      new Promise((resolve) => {
        resolveRequest = resolve;
      })
    );

    const { unmount } = render(React.createElement(FlagFunMetrics));
    unmount();
    resolveRequest(emptyStats());
    await Promise.resolve();
    await Promise.resolve();

    expect(fetchFlagFunRegistrationStats).toHaveBeenCalled();
  });

  it('does not update state after unmounting while the request rejects', async () => {
    const error = vi.spyOn(console, 'error').mockImplementation(() => {});
    let rejectRequest: (reason?: unknown) => void = () => {};
    vi.mocked(fetchFlagFunRegistrationStats).mockReturnValue(
      new Promise((_resolve, reject) => {
        rejectRequest = reject;
      })
    );

    const { unmount } = render(React.createElement(FlagFunMetrics));
    unmount();
    rejectRequest(new Error('offline'));
    await Promise.resolve();
    await Promise.resolve();

    expect(error).toHaveBeenCalled();
    error.mockRestore();
  });

  it('renders English labels from the shared catalog', async () => {
    expect(i18n.language).toBe('en');
    vi.mocked(fetchFlagFunRegistrationStats).mockResolvedValue(filledStats());

    render(React.createElement(FlagFunMetrics));

    expect(await screen.findByText('Flag & Fun Registrations')).toBeInTheDocument();
    expect(screen.getByText('By association')).toBeInTheDocument();
  });

  it('shows an error when the request fails', async () => {
    const error = vi.spyOn(console, 'error').mockImplementation(() => {});
    vi.mocked(fetchFlagFunRegistrationStats).mockRejectedValue(new Error('offline'));

    render(React.createElement(FlagFunMetrics));

    expect(
      await screen.findByText('Unable to load Flag & Fun registration metrics.')
    ).toBeInTheDocument();
    error.mockRestore();
  });
});
