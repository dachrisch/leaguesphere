import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import SidelinePanel from '../SidelinePanel';
import { SidelineEntry } from '../../common/types';

function entry(overrides: Partial<SidelineEntry>): SidelineEntry {
  return {
    id: 1,
    first_name: 'Petra',
    last_name: 'Physio',
    pass_number: 424242,
    role: 'Physio',
    present: false,
    ...overrides
  };
}

describe('SidelinePanel', () => {
  it('renders nothing without sideline entries', () => {
    const { container } = render(<SidelinePanel entries={[]} onToggle={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('renders the sideline table with role, name, pass number and counter', () => {
    const entries = [
      entry({ id: 1, first_name: 'Petra', last_name: 'Physio', role: 'Trainer', present: true }),
      entry({ id: 2, first_name: 'Tom', last_name: 'Trainer', role: 'Physio', present: true }),
      entry({ id: 3, first_name: 'Anna', last_name: 'Betz', role: 'Betreuer', present: false }),
      entry({ id: 4, first_name: 'Clara', last_name: 'Cheer', role: 'Cheerleader', present: true }),
      entry({ id: 5, first_name: 'Sven', last_name: 'Sonst', role: 'Sonstiges', present: false })
    ];
    render(<SidelinePanel entries={entries} onToggle={vi.fn()} />);
    expect(screen.getByText('3 von 5 anwesend')).toBeInTheDocument();
    expect(screen.getByText('Rolle')).toBeInTheDocument();
    expect(screen.getByText('Name')).toBeInTheDocument();
    expect(screen.getByText('Passnr')).toBeInTheDocument();
    expect(screen.getByText('Petra Physio')).toBeInTheDocument();
    expect(screen.getAllByText('424242').length).toBe(5);
    expect(screen.getAllByText(/Trainer/).length).toBeGreaterThan(0);
  });

  it('opens the detail popup on row click and selects the person', () => {
    const onToggle = vi.fn();
    render(<SidelinePanel entries={[entry({ id: 7 })]} onToggle={onToggle} />);
    fireEvent.click(screen.getByText('Petra Physio'));
    expect(screen.getByText('Passnummer:')).toBeInTheDocument();
    expect(screen.getByText('Rolle:')).toBeInTheDocument();
    expect(screen.getByDisplayValue('Petra Physio')).toBeInTheDocument();
    expect(screen.getByDisplayValue('424242')).toBeInTheDocument();
    expect(screen.getByDisplayValue('Physio')).toBeInTheDocument();
    fireEvent.click(document.querySelector('.modal-button-middle') as HTMLElement);
    expect(onToggle).toHaveBeenCalledWith(7);
  });

  it('skips a person with the next arrow', () => {
    const entries = [
      entry({ id: 1, first_name: 'Petra', last_name: 'Physio' }),
      entry({ id: 2, first_name: 'Tom', last_name: 'Trainer', role: 'Trainer' })
    ];
    render(<SidelinePanel entries={entries} onToggle={vi.fn()} />);
    fireEvent.click(screen.getByText('Petra Physio'));
    fireEvent.click(document.querySelector('.modal-button-right') as HTMLElement);
    expect(screen.getByDisplayValue('Tom Trainer')).toBeInTheDocument();
  });

  it('navigates back, closes on the last right arrow and on close', async () => {
    const entries = [
      entry({ id: 1, first_name: 'Petra', last_name: 'Physio' }),
      entry({ id: 2, first_name: 'Tom', last_name: 'Trainer', role: 'Trainer' })
    ];
    render(<SidelinePanel entries={entries} onToggle={vi.fn()} />);
    fireEvent.click(document.querySelectorAll('tbody tr')[0]);
    const left = document.querySelector('.modal-button-left') as HTMLElement;
    const right = document.querySelector('.modal-button-right') as HTMLElement;
    fireEvent.click(left);
    expect(screen.getByDisplayValue('Petra Physio')).toBeInTheDocument();
    fireEvent.click(right);
    expect(screen.getByDisplayValue('Tom Trainer')).toBeInTheDocument();
    fireEvent.click(right);
    await waitFor(() =>
      expect(document.querySelector('.modal.show')).toBeNull()
    );
    fireEvent.click(document.querySelectorAll('tbody tr')[0]);
    expect(screen.getByDisplayValue('Petra Physio')).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText('Close'));
    await waitFor(() =>
      expect(document.querySelector('.modal.show')).toBeNull()
    );
  });

  it('locks a banned entry and shows the ban message', () => {
    render(
      <SidelinePanel
        entries={[
          entry({
            id: 9,
            present: true,
            isBanned: true,
            validationError: 'Gesperrt bis 01.02.2030 (§147).'
          })
        ]}
        onToggle={vi.fn()}
      />
    );
    expect(screen.getByText(/Gesperrt bis 01.02.2030/)).toBeInTheDocument();
    fireEvent.click(screen.getByText('Petra Physio'));
    const selectButton = document.querySelector('.modal-button-middle') as HTMLButtonElement;
    expect(selectButton).toBeDisabled();
    expect(screen.getByText('Person ist anwesend.')).toBeInTheDocument();
  });
});
