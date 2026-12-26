import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import RosterOverview from '../RosterOverview';
import { Team, TeamData, Player } from '../../common/types';

import { vi } from 'vitest';
import * as games from '../../common/games';

// Mock dependencies
vi.mock('../../common/games', () => ({
  getRosterList: vi.fn(),
  submitRoster: vi.fn(),
  getApprovalUrl: vi.fn()
}));

const mockSetMessage = vi.fn();
vi.mock('../../hooks/useMessage', () => ({
  __esModule: true,
  default: () => ({
    setMessage: mockSetMessage
  })
}));

interface MockRosterTableProps {
  team: Team;
}

vi.mock('../RosterTable', () => ({
  default: function MockRosterTable(props: MockRosterTableProps) {
    return (
      <div data-testid="roster-table">
        Roster Table for {props.team.name}
      </div>
    );
  }
}));

const mockValidateAndUpdate = vi.fn();

vi.mock('../../utils/validation', () => ({
  default: class MockValidator {
    validateAndUpdate = mockValidateAndUpdate;
  }
}));

describe('RosterOverview', () => {
  const mockPlayer: Player = {
    id: 1,
    first_name: 'John',
    last_name: 'Doe',
    pass_number: 12345,
    jersey_number: 10,
    isSelected: false
  };

  const mockTeam: Team = {
    name: 'Test Team',
    roster: [mockPlayer],
    sideline: [],
    validator: {
      minimum_player_strength: 5,
      maximum_player_strength: 12
    }
  };

  const mockTeamData: TeamData = {
    team: mockTeam,
    additionalTeams: [],
    official_name: 'Test Official',
    note: null
  };

  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(games.getRosterList).mockResolvedValue(mockTeamData);
    vi.mocked(games.submitRoster).mockResolvedValue(undefined);
    vi.mocked(games.getApprovalUrl).mockResolvedValue('https://approval.url');
  });

  const renderWithRouter = () => {
    return render(
      <MemoryRouter initialEntries={['/team/123/gameday/1']}>
        <Routes>
          <Route path="/team/:teamId/gameday/:gamedayId" element={<RosterOverview />} />
        </Routes>
      </MemoryRouter>
    );
  };

  it('renders team information after loading', async () => {
    renderWithRouter();
    
    await waitFor(() => {
      expect(screen.getByText('Spielendenliste Test Team')).toBeInTheDocument();
    });
    
    // Not the main action: "Passcheck starten" below it is.
    expect(screen.getByText('Auswahl abbrechen')).toHaveClass('btn-outline-danger');
    expect(screen.getByText('Passcheck starten')).toBeInTheDocument();
  });

  it('loads roster data on mount', async () => {
    renderWithRouter();

    await waitFor(() => {
      expect(games.getRosterList).toHaveBeenCalledWith('123', '1');
    });
  });

  it('handles search functionality', async () => {
    renderWithRouter();
    
    await waitFor(() => {
      expect(screen.getByPlaceholderText('Test Team durchsuchen ...')).toBeInTheDocument();
    });
    
    const searchInput = screen.getByPlaceholderText('Test Team durchsuchen ...');
    fireEvent.change(searchInput, { target: { value: 'John' } });
    
    expect(searchInput).toHaveValue('John');
  });

  it('shows start button initially', async () => {
    renderWithRouter();
    
    await waitFor(() => {
      expect(screen.getByText('Passcheck starten')).toBeInTheDocument();
    });
  });

  it('hides start button after clicking it', async () => {
    renderWithRouter();
    
    await waitFor(() => {
      expect(screen.getByText('Passcheck starten')).toBeInTheDocument();
    });
    
    const startButton = screen.getByText('Passcheck starten');
    fireEvent.click(startButton);
    
    expect(screen.queryByText('Passcheck starten')).not.toBeInTheDocument();
  });

  it('handles form submission', async () => {
    // Set minimum_player_strength to 0 to enable submit button
    const teamDataNoMinimum: TeamData = {
      ...mockTeamData,
      team: {
        ...mockTeam,
        sideline: [
          {
            id: 5,
            first_name: 'Petra',
            last_name: 'Physio',
            pass_number: 424242,
            role: 'Physio',
            present: false
          },
          {
            id: 6,
            first_name: 'Tom',
            last_name: 'Trainer',
            pass_number: 434343,
            role: 'Trainer',
            present: true,
            isBanned: true,
            validationError: 'Gesperrt bis 01.02.2030 (§147).'
          }
        ],
        validator: {
          ...mockTeam.validator,
          minimum_player_strength: 0
        }
      }
    };
    vi.mocked(games.getRosterList).mockResolvedValue(teamDataNoMinimum);

    renderWithRouter();

    await waitFor(() => {
      expect(screen.getByText('Passcheck starten')).toBeInTheDocument();
    });

    // Start passcheck
    const startButton = screen.getByText('Passcheck starten');
    fireEvent.click(startButton);

    // Fill official name and a note (the note is echoed in the confirm dialog)
    const officialInput = screen.getByPlaceholderText('Vor- und Nachname Official');
    fireEvent.change(officialInput, { target: { value: 'New Official' } });
    const noteInput = screen.getByPlaceholderText(
      'Anmerkungen - z.B. Equipmentauffälligkeiten, Feedback zum Tool, etc.'
    );
    fireEvent.change(noteInput, { target: { value: 'Testnotiz' } });

    // Open the sideline popup for the first entry, select it and close the
    // popup: it is saved with the same PUT.
    fireEvent.click(screen.getByText('Petra Physio'));
    fireEvent.click(document.querySelector('.modal-button-middle') as HTMLElement);
    fireEvent.click(screen.getByLabelText('Close'));

    // Submit form
    const submitButton = screen.getByText('Passliste abschicken');
    fireEvent.click(submitButton);

    // Confirm in modal
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Passliste bestätigen' })).toBeInTheDocument();
    });
    const modalBody = document.querySelector('.modal.show .modal-body') as HTMLElement;
    expect(modalBody.textContent).toMatch(
      /Anzahl Spielende: 0\s*Anzahl Sideline-Personal: 1\s*Team:/
    );
    expect(modalBody.textContent).toContain('Anmerkungen: Testnotiz');

    const confirmButton = screen.getByRole('button', { name: 'Passliste bestätigen' });
    fireEvent.click(confirmButton);

    await waitFor(() => {
      expect(games.submitRoster).toHaveBeenCalled();
    });
    expect(games.submitRoster).toHaveBeenCalledWith(
      expect.objectContaining({
        data: expect.objectContaining({
          sideline: [
            { id: 5, present: true },
            { id: 6, present: false }
          ]
        })
      })
    );
  });

  it('handles approval URL loading', async () => {
    renderWithRouter();

    await waitFor(() => {
      expect(screen.getByText('Equipment-Genehmigung öffnen')).toBeInTheDocument();
    });

    const approvalButton = screen.getByText('Equipment-Genehmigung öffnen');
    fireEvent.click(approvalButton);

    await waitFor(() => {
      expect(games.getApprovalUrl).toHaveBeenCalledWith('123');
    });
  });

  it('handles API errors', async () => {
    const error = new Error('API Error');
    vi.mocked(games.getRosterList).mockRejectedValue(error);

    renderWithRouter();

    await waitFor(() => {
      expect(mockSetMessage).toHaveBeenCalledWith({ text: 'API Error' });
    });
  });

  it('offers only the way back after the roster request failed', async () => {
    vi.mocked(games.getRosterList).mockRejectedValue({ message: 'Keine Regel' });
    render(
      <MemoryRouter initialEntries={['/team/123/gameday/1']}>
        <Routes>
          <Route path="/" element={<p>Spielauswahl</p>} />
          <Route path="/team/:teamId/gameday/:gamedayId" element={<RosterOverview />} />
        </Routes>
      </MemoryRouter>
    );

    expect(
      await screen.findByRole('heading', { name: 'Spielendenliste nicht verfügbar' })
    ).toBeInTheDocument();
    // the reason is the app's message, which stays
    expect(mockSetMessage).toHaveBeenLastCalledWith({ text: 'Keine Regel' });
    expect(screen.queryByText(/Lädt/)).not.toBeInTheDocument();
    expect(screen.queryByText('Passcheck starten')).not.toBeInTheDocument();
    expect(screen.queryByTestId('roster-table')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Zurück zur Spielauswahl' }));
    expect(screen.getByText('Spielauswahl')).toBeInTheDocument();
    expect(mockSetMessage).toHaveBeenLastCalledWith({ text: '' });
  });

  it('renders with additional teams', async () => {
    const teamDataWithAdditional: TeamData = {
      ...mockTeamData,
      additionalTeams: [
        {
          name: 'Additional Team',
          roster: [mockPlayer],
          sideline: [],
          validator: {}
        }
      ]
    };

    vi.mocked(games.getRosterList).mockResolvedValue(teamDataWithAdditional);

    renderWithRouter();

    await waitFor(() => {
      expect(screen.getByPlaceholderText('Listen durchsuchen ...')).toBeInTheDocument();
    });
  });

  it('handles navigation back', async () => {
    renderWithRouter();
    
    await waitFor(() => {
      expect(screen.getByText('Auswahl abbrechen')).toBeInTheDocument();
    });
    
    const backButton = screen.getByText('Auswahl abbrechen');
    fireEvent.click(backButton);
    
    // Navigation is handled by react-router
  });
});