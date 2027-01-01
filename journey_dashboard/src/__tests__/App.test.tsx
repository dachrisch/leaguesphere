/**
 * Tests for App with JourneyLayout integration
 *
 * Coverage targets:
 * - JourneyLayout component renders correctly
 * - Dashboard content renders properly
 * - Component hierarchy: App → JourneyLayout → content
 */

import '@testing-library/jest-dom/vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { BrowserRouter } from 'react-router-dom';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import App from '../App';
import { fetchGlobalAdoption } from '../utils/api';

// Mock the API calls to prevent actual HTTP requests
vi.mock('../utils/api', () => ({
  fetchJourneySessions: vi.fn(() => Promise.resolve({ sessions: [], summary: { n_sessions: 0, n_users: 0, users: [], n_events: 0, date_min: null, date_max: null, top_events: [] } })),
  fetchGlobalAdoption: vi.fn(() => Promise.resolve({
    gameday: { opens: 0 },
    passcheck: { opens: 0 },
    scorecard: { opens: 0 }
  })),
}));

// Mock the child components to simplify testing
vi.mock('../components/AdoptionMetrics', () => ({
  AdoptionMetrics: () => <div data-testid="adoption-metrics">Adoption Metrics</div>,
}));

vi.mock('../components/OfficialsSelfServiceMetrics', () => ({
  OfficialsSelfServiceMetrics: () => (
    <div data-testid="officials-selfservice">Officials Self-Service Metrics</div>
  ),
}));

vi.mock('../components/FlagFunMetrics', () => ({
  FlagFunMetrics: () => (
    <div data-testid="flagfun-metrics">Flag &amp; Fun Registration Metrics</div>
  ),
}));

vi.mock('../components/RosterManagementMetrics', () => ({
  RosterManagementMetrics: () => (
    <div data-testid="roster-management">Roster Management Metrics</div>
  ),
}));

vi.mock('../components/UserJourneys', () => ({
  UserJourneys: () => <div data-testid="user-journeys">User Journeys</div>,
}));

vi.mock('../components/game-progress/GameProgressPage', () => ({
  default: () => <div data-testid="progress-page">Progress Page</div>,
}));

describe('App with JourneyLayout', () => {
  beforeEach(() => {
    // Clear localStorage before each test
    localStorage.clear();
  });

  it('should render page title in content area', async () => {
    render(
      <BrowserRouter>
        <App />
      </BrowserRouter>
    );

    await waitFor(() => {
      const title = screen.getByText('Global Journey Dashboard');
      expect(title).toBeInTheDocument();
    });
  });

  it('logs the session fallback when no token is stored', async () => {
    const log = vi.spyOn(console, 'log').mockImplementation(() => {});
    render(
      <BrowserRouter>
        <App />
      </BrowserRouter>
    );
    await waitFor(() => {
      expect(log).toHaveBeenCalledWith(
        'No auth token found in localStorage, falling back to session authentication'
      );
    });
    log.mockRestore();
  });

  it('does not log the fallback when the canonical token is present', async () => {
    localStorage.setItem('token', 'abc');
    const log = vi.spyOn(console, 'log').mockImplementation(() => {});
    render(
      <BrowserRouter>
        <App />
      </BrowserRouter>
    );
    await waitFor(() => screen.getByText('Global Journey Dashboard'));
    expect(log).not.toHaveBeenCalledWith(
      'No auth token found in localStorage, falling back to session authentication'
    );
    log.mockRestore();
  });

  it('renders the progress page on the progress path', async () => {
    window.history.pushState({}, '', '/gamedays/progress/');
    render(
      <BrowserRouter>
        <App />
      </BrowserRouter>
    );
    expect(await screen.findByTestId('progress-page')).toBeInTheDocument();
    window.history.pushState({}, '', '/');
  });

  it('logs an adoption fetch failure without crashing', async () => {
    vi.mocked(fetchGlobalAdoption).mockRejectedValueOnce(new Error('offline'));
    const error = vi.spyOn(console, 'error').mockImplementation(() => {});
    render(
      <BrowserRouter>
        <App />
      </BrowserRouter>
    );
    await waitFor(() => {
      expect(error).toHaveBeenCalledWith(
        'Failed to load dashboard data:',
        expect.any(Error)
      );
    });
    error.mockRestore();
  });

  it('should render main content components', async () => {
    render(
      <BrowserRouter>
        <App />
      </BrowserRouter>
    );

    await waitFor(() => {
      expect(screen.getByTestId('adoption-metrics')).toBeInTheDocument();
      expect(screen.getByTestId('officials-selfservice')).toBeInTheDocument();
      expect(screen.getByTestId('flagfun-metrics')).toBeInTheDocument();
      expect(screen.getByTestId('roster-management')).toBeInTheDocument();
      expect(screen.getByTestId('user-journeys')).toBeInTheDocument();
    });
  });
});
