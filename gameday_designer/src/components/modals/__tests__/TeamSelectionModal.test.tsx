/**
 * Characterization tests for TeamSelectionModal (N4 / FE6).
 *
 * Pins how the modal loads the selectable teams before FE6 moves its
 * backend call behind a hook: when it fetches, with which arguments, how a
 * backend team maps to a GlobalTeam, and what happens on failure.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import '@testing-library/jest-dom';
import TeamSelectionModal from '../TeamSelectionModal';
import { getTeamColor } from '../../../utils/tournamentConstants';

const { designerApi } = vi.hoisted(() => ({
  designerApi: {
    getLeagueTeams: vi.fn(),
    getConfig: vi.fn(),
  },
}));

// The component reaches the backend through its hook (FE6): mock the hook.
vi.mock('../../../hooks/api/useTeamSelectionActions', () => ({
  useTeamSelectionActions: () => designerApi,
}));
vi.mock('../../../hooks/api/useTemplateLibraryActions', () => ({
  useTemplateLibraryActions: () => designerApi,
}));

const LEAGUE_TEAMS = [
  { id: 138, name: 'Aachen', association_abbr: 'NRW' },
  { id: 522, name: 'Bamberg' },
];

describe('TeamSelectionModal', () => {
  beforeEach(() => {
    vi.mocked(designerApi.getLeagueTeams).mockResolvedValue(LEAGUE_TEAMS);
    vi.mocked(designerApi.getConfig).mockResolvedValue({
      mock_teams: false,
      permissions: {
        'template.share': false,
        'template.share_global': false,
        'team.create_mock': false,
      },
      username: 'u',
      avatar_url: null,
    });
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  it('does not fetch teams while hidden', () => {
    render(
      <TeamSelectionModal show={false} onHide={vi.fn()} onSelect={vi.fn()} groupId="g1" gamedayId={7} />
    );
    expect(designerApi.getLeagueTeams).not.toHaveBeenCalled();
  });

  it('fetches the league teams of the gameday when shown and lists them', async () => {
    render(
      <TeamSelectionModal show onHide={vi.fn()} onSelect={vi.fn()} groupId="g1" gamedayId={7} />
    );

    expect(await screen.findByText('Aachen')).toBeInTheDocument();
    expect(screen.getByText('Bamberg')).toBeInTheDocument();
    expect(designerApi.getLeagueTeams).toHaveBeenCalledTimes(1);
    expect(designerApi.getLeagueTeams).toHaveBeenCalledWith(7, { allTeams: false });
  });

  it('defaults the gameday id to 0 and forwards allTeams', async () => {
    render(<TeamSelectionModal show onHide={vi.fn()} onSelect={vi.fn()} groupId="g1" allTeams />);

    expect(await screen.findByText('Aachen')).toBeInTheDocument();
    expect(designerApi.getLeagueTeams).toHaveBeenCalledWith(0, { allTeams: true });
  });

  it('maps a picked backend team to a GlobalTeam and closes', async () => {
    const onSelect = vi.fn();
    const onHide = vi.fn();
    render(<TeamSelectionModal show onHide={onHide} onSelect={onSelect} groupId="g1" gamedayId={7} />);

    fireEvent.click(await screen.findByText('Aachen'));
    fireEvent.click(screen.getByRole('button', { name: /apply to gameday/i }));

    expect(onSelect).toHaveBeenCalledWith([
      {
        id: '138',
        label: 'Aachen',
        groupId: null,
        order: 0,
        color: getTeamColor(0),
        associationAbbr: 'NRW',
      },
    ]);
    expect(onHide).toHaveBeenCalledTimes(1);
  });

  it('logs a failed fetch and shows the empty picker', async () => {
    const error = new Error('boom');
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {});
    vi.mocked(designerApi.getLeagueTeams).mockRejectedValueOnce(error);

    render(
      <TeamSelectionModal show onHide={vi.fn()} onSelect={vi.fn()} groupId="g1" gamedayId={7} />
    );

    expect(await screen.findByText(/no league teams found/i)).toBeInTheDocument();
    await waitFor(() =>
      expect(consoleError).toHaveBeenCalledWith('Failed to load teams:', error)
    );
    consoleError.mockRestore();
  });
});
