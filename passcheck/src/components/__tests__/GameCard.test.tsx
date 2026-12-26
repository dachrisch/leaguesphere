import { act, render, screen, within } from '@testing-library/react';
import GameCard from '../GameCard';
import { Game } from '../../common/types';
import i18n from '../../i18n/testConfig';

describe('GameCard', () => {
  const mockGame: Game = {
    gameday_id: 1,
    field: 2,
    scheduled: '2024-01-01T14:00:00Z',
    away: {
      id: 101,
      name: 'Away Team',
      isChecked: false
    },
    home: {
      id: 102,
      name: 'Home Team',
      isChecked: false
    }
  };

  it('renders game information correctly', () => {
    render(<GameCard game={mockGame} />);
    
    expect(screen.getByText('2024- Uhr: Feld 2')).toBeInTheDocument();
    expect(screen.getByText('Away Team')).toBeInTheDocument();
    expect(screen.getByText('Home Team')).toBeInTheDocument();
  });

  it('renders buttons with correct href attributes', () => {
    render(<GameCard game={mockGame} />);
    
    const awayButton = screen.getByRole('button', { name: /Away Team/ });
    const homeButton = screen.getByRole('button', { name: /Home Team/ });
    
    expect(awayButton).toHaveAttribute('href', '#/team/101/gameday/1');
    expect(homeButton).toHaveAttribute('href', '#/team/102/gameday/1');
  });

  it('shows a side that is not decided yet without a way to check it', () => {
    render(
      <GameCard
        game={{
          ...mockGame,
          home: { id: 7, name: 'Gewinner HF1', isChecked: false, isCheckable: false },
        }}
      />
    );

    const placeholder = screen.getByText('Gewinner HF1');
    expect(placeholder.closest('a, button')).toBeNull();
    expect(screen.getByText('Team steht noch nicht fest')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Away Team/ })).toBeInTheDocument();
  });

  afterEach(async () => {
    await act(() => i18n.changeLanguage('de'));
  });

  const renderTeams = (homeChecked: boolean, awayChecked: boolean) =>
    render(
      <GameCard
        game={{
          ...mockGame,
          home: { ...mockGame.home, isChecked: homeChecked },
          away: { ...mockGame.away, isChecked: awayChecked },
        }}
      />
    );

  it.each([
    [false, 'Offen', 'bg-primary'],
    [true, 'Geprüft', 'bg-success'],
  ])('says in words whether a team is checked (%s)', (isChecked, status, colour) => {
    renderTeams(isChecked, !isChecked);

    const homeButton = screen.getByRole('button', { name: `Home Team ${status}` });
    expect(within(homeButton).getByText(status)).toHaveClass('badge', colour);
  });

  it('shows the status in English', async () => {
    await act(() => i18n.changeLanguage('en'));
    renderTeams(true, false);

    expect(screen.getByRole('button', { name: 'Home Team Checked' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Away Team Open' })).toBeInTheDocument();
  });

  it('keeps the same button colour for open and checked teams', () => {
    renderTeams(true, false);

    screen.getAllByRole('button').forEach(button => {
      expect(button).toHaveClass('btn-outline-secondary');
    });
  });

  it('has large button size', () => {
    render(<GameCard game={mockGame} />);
    
    const buttons = screen.getAllByRole('button');
    buttons.forEach(button => {
      expect(button).toHaveClass('btn-lg');
    });
  });

  it('renders time in correct format', () => {
    render(<GameCard game={mockGame} />);
    
    expect(screen.getByText('2024- Uhr: Feld 2')).toBeInTheDocument();
  });
});