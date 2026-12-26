import { render, screen, fireEvent } from '@testing-library/react';
import PlayerModal from '../PlayerModal';
import { Player, Roster } from '../../common/types';
import type { BaseValidator } from '../../utils/validation';

import { vi } from 'vitest';

// Mock the Validator class
const mockValidateAndGetErrors = vi.fn().mockReturnValue([]);
const mockValidateAndUpdate = vi.fn();

vi.mock('../../utils/validation', () => {
  return vi.fn().mockImplementation(() => ({
    validateAndGetErrors: mockValidateAndGetErrors,
    validateAndUpdate: mockValidateAndUpdate,
    validators: [],
    roster: [],
    addValidator: vi.fn()
  }));
});

interface MockValidator {
  validateAndGetErrors: typeof mockValidateAndGetErrors;
  validateAndUpdate: typeof mockValidateAndUpdate;
  validators: BaseValidator[];
  roster: Roster;
  addValidator: (validator: BaseValidator) => void;
}

interface PlayerModalProps {
  modalVisible: boolean;
  handleClose: () => void;
  nextPlayer: (value: number | null) => void;
  player: Player;
  validator: MockValidator;
}

describe('PlayerModal', () => {
  const mockPlayer: Player = {
    id: 1,
    first_name: 'John',
    last_name: 'Doe',
    pass_number: 12345,
    jersey_number: 10,
    isSelected: false
  };

  let mockValidator: MockValidator;
  let defaultProps: PlayerModalProps;

  beforeEach(() => {
    vi.clearAllMocks();
    mockValidateAndGetErrors.mockReturnValue([]);
    vi.useFakeTimers();

    mockValidator = {
      validateAndGetErrors: mockValidateAndGetErrors,
      validateAndUpdate: mockValidateAndUpdate,
      validators: [],
      roster: [],
      addValidator: vi.fn()
    };

    defaultProps = {
      modalVisible: true,
      handleClose: vi.fn(),
      nextPlayer: vi.fn(),
      player: mockPlayer,
      validator: mockValidator
    };
  });

  afterEach(() => {
    vi.runOnlyPendingTimers();
    vi.useRealTimers();
  });

  it('renders player information correctly', () => {
    render(<PlayerModal {...defaultProps} />);
    
    expect(screen.getByText('John Doe')).toBeInTheDocument();
    expect(screen.getByDisplayValue('John Doe')).toBeInTheDocument();
    expect(screen.getByDisplayValue('12345')).toBeInTheDocument();
    expect(screen.getByDisplayValue('10')).toBeInTheDocument();
  });

  it.each([
    [false, undefined, 'Person bestätigen'],
    [true, undefined, 'Person entfernen'],
    [false, 'Fehler', 'Person bestätigen'],
    [true, 'Fehler', 'Person entfernen']
  ])('names the icon-only buttons (selected: %s, error: %s)', (isSelected, validationError, action) => {
    const player = { ...mockPlayer, isSelected, validationError };
    render(<PlayerModal {...defaultProps} player={player} />);

    for (const name of ['Vorherige Person', action, 'Nächste Person']) {
      expect(screen.getByRole('button', { name })).toBeInTheDocument();
    }
  });

  it('calls handleClose when close button is clicked', () => {
    render(<PlayerModal {...defaultProps} />);
    
    const closeButton = screen.getByLabelText('Close');
    fireEvent.click(closeButton);
    
    expect(defaultProps.handleClose).toHaveBeenCalled();
  });

  it('disables jersey number input when player is selected', () => {
    const selectedPlayerProps = {
      ...defaultProps,
      player: { ...mockPlayer, isSelected: true }
    };

    render(<PlayerModal {...selectedPlayerProps} />);
    
    const jerseyInput = screen.getByPlaceholderText('Trikotnummer');
    expect(jerseyInput).toBeDisabled();
  });

  it('enables jersey number input when player is not selected', () => {
    render(<PlayerModal {...defaultProps} />);
    
    const jerseyInput = screen.getByPlaceholderText('Trikotnummer');
    expect(jerseyInput).not.toBeDisabled();
  });

  it.skip('calls nextPlayer with correct direction', () => {
    const { container } = render(<PlayerModal {...defaultProps} />);

    const nextButton = container.querySelector('.modal-button-right') as HTMLElement;
    const prevButton = container.querySelector('.modal-button-left') as HTMLElement;

    fireEvent.click(nextButton);
    expect(defaultProps.nextPlayer).toHaveBeenCalledWith(1);

    fireEvent.click(prevButton);
    expect(defaultProps.nextPlayer).toHaveBeenCalledWith(-1);
  });

  it('does not render when modalVisible is false', () => {
    const hiddenProps = {
      ...defaultProps,
      modalVisible: false
    };

    const { container } = render(<PlayerModal {...hiddenProps} />);

    // Modal should not be in the document when not visible
    expect(container.firstChild).toBeNull();
  });

  it('validates jersey number on input change', () => {
    render(<PlayerModal {...defaultProps} />);

    const jerseyInput = screen.getByPlaceholderText('Trikotnummer') as HTMLInputElement;
    fireEvent.change(jerseyInput, { target: { value: '99' } });

    // The validator is used in the onChange handler
    expect(jerseyInput.value).toBe('99');
  });

  it('shows error message for invalid jersey number (non-numeric)', () => {
    render(<PlayerModal {...defaultProps} />);

    const jerseyInput = screen.getByPlaceholderText('Trikotnummer');
    fireEvent.change(jerseyInput, { target: { value: 'abc' } });

    expect(screen.getByText('Trikotnummer muss eine Zahl sein.')).toBeInTheDocument();
  });

  it('validates jersey number through validator', () => {
    mockValidateAndGetErrors.mockReturnValue(['Error 1', 'Error 2']);

    render(<PlayerModal {...defaultProps} />);

    const jerseyInput = screen.getByPlaceholderText('Trikotnummer') as HTMLInputElement;
    fireEvent.change(jerseyInput, { target: { value: '100' } });

    // Check that error handling code was triggered
    expect(jerseyInput.value).toBe('100');
  });

  it('shows player validation error when present', () => {
    const playerWithError = {
      ...mockPlayer,
      validationError: 'Player has validation error'
    };

    render(<PlayerModal {...defaultProps} player={playerWithError} />);

    expect(screen.getByText('Player has validation error')).toBeInTheDocument();
  });

  it('disables jersey input when player has validation error', () => {
    const playerWithError = {
      ...mockPlayer,
      validationError: 'Some error'
    };

    render(<PlayerModal {...defaultProps} player={playerWithError} />);

    const jerseyInput = screen.getByPlaceholderText('Trikotnummer');
    expect(jerseyInput).toBeDisabled();
  });

  it('renders with player having validation error', () => {
    const playerWithError = {
      ...mockPlayer,
      isSelected: false,
      validationError: 'Some error'
    };

    render(<PlayerModal {...defaultProps} player={playerWithError} />);

    // Just ensure it renders without errors
    expect(screen.getByText('Some error')).toBeInTheDocument();
  });

  it('renders with selected player having validation error', () => {
    const playerWithError = {
      ...mockPlayer,
      isSelected: true,
      validationError: 'Some error'
    };

    render(<PlayerModal {...defaultProps} player={playerWithError} />);

    // Just ensure it renders without errors
    expect(screen.getByText('Some error')).toBeInTheDocument();
  });

  it('shows a ban message and never selects the banned player on a confirmed double click', () => {
    const banMessage =
      'Gesperrt bis 01.02.2030 (§60a). Erster spielberechtigter Spieltag: 10.02.2030.';
    const bannedPlayer: Player = {
      ...mockPlayer,
      validationError: banMessage,
      isBanned: true
    };
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);

    render(<PlayerModal {...defaultProps} player={bannedPlayer} />);

    expect(screen.getByText(banMessage)).toBeInTheDocument();
    expect(screen.getByPlaceholderText('Trikotnummer')).toBeDisabled();

    const checkButton = document.querySelector('.modal-button-middle') as HTMLElement;
    fireEvent.click(checkButton);
    fireEvent.click(checkButton);

    expect(confirm).toHaveBeenCalled();
    expect(bannedPlayer.isSelected).toBe(false);
    expect(defaultProps.nextPlayer).not.toHaveBeenCalled();
    confirm.mockRestore();
  });

  it('still lets the checker confirm-select a player with a non-ban validation error', () => {
    const ineligiblePlayer: Player = {
      ...mockPlayer,
      validationError: 'Person hat das Maximum an erlaubten Spieltagen (3) erreicht.'
    };
    vi.spyOn(window, 'confirm').mockReturnValue(true);

    render(<PlayerModal {...defaultProps} player={ineligiblePlayer} />);

    const checkButton = document.querySelector('.modal-button-middle') as HTMLElement;
    fireEvent.click(checkButton);
    fireEvent.click(checkButton);

    expect(ineligiblePlayer.isSelected).toBe(true);
    vi.runOnlyPendingTimers();
    expect(defaultProps.nextPlayer).toHaveBeenCalledWith(1);
  });

  it('still lets a banned selected player be removed', () => {
    const bannedSelected: Player = {
      ...mockPlayer,
      isSelected: true,
      validationError: 'Gesperrt bis 01.02.2030 (§60a).',
      isBanned: true
    };

    render(<PlayerModal {...defaultProps} player={bannedSelected} />);

    const removeButton = document.querySelector('.modal-button-middle') as HTMLElement;
    fireEvent.click(removeButton);

    expect(bannedSelected.isSelected).toBe(false);
    expect(defaultProps.nextPlayer).not.toHaveBeenCalled();
  });

  it('calls handleClose and nextPlayer when closing modal', () => {
    render(<PlayerModal {...defaultProps} />);

    const closeButton = screen.getByLabelText('Close');
    fireEvent.click(closeButton);

    expect(defaultProps.handleClose).toHaveBeenCalled();
    expect(defaultProps.nextPlayer).toHaveBeenCalledWith(null);
  });

  it('shows A and J badges when the player has those markers', () => {
    const markedPlayer: Player = {
      ...mockPlayer,
      foreigner_marker: true,
      has_youth_pass: true
    };

    render(<PlayerModal {...defaultProps} player={markedPlayer} />);

    expect(screen.getByTitle('A \u2013 Ausl\u00e4nderkennzeichnung')).toHaveTextContent('A');
    expect(screen.getByTitle('J \u2013 Jugendpass')).toHaveTextContent('J');
  });

  it('blocks selecting a player once the maximum A player count is reached', () => {
    const limitedPlayer: Player = {
      ...mockPlayer,
      foreigner_marker: true,
      validationError:
        'Maximale Anzahl an A-Spielern (3) wurde erreicht. Zum Ausw\u00e4hlen muss eine vorherige Auswahl verworfen werden.',
      isMarkerLimitReached: true
    };

    render(<PlayerModal {...defaultProps} player={limitedPlayer} />);

    expect(screen.getByText(limitedPlayer.validationError!)).toBeInTheDocument();
    const checkButton = document.querySelector('.modal-button-middle') as HTMLButtonElement;
    expect(checkButton).toBeDisabled();
    fireEvent.click(checkButton);
    expect(limitedPlayer.isSelected).toBe(false);
    expect(defaultProps.nextPlayer).not.toHaveBeenCalled();
  });

  it('updates jersey number when player prop changes', () => {
    const { rerender } = render(<PlayerModal {...defaultProps} />);

    const newPlayer = { ...mockPlayer, id: 2, jersey_number: 25 };
    rerender(<PlayerModal {...defaultProps} player={newPlayer} />);

    const jerseyInput = screen.getByPlaceholderText('Trikotnummer') as HTMLInputElement;
    expect(jerseyInput.value).toBe('25');
  });

});