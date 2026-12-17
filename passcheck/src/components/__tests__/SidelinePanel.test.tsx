import { fireEvent, render, screen } from '@testing-library/react';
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

  it('shows the role and counts the present entries', () => {
    const entries = [
      entry({ id: 1, role: 'Trainer', present: true }),
      entry({ id: 2, role: 'Physio', present: true }),
      entry({ id: 3, role: 'Betreuer', present: false }),
      entry({ id: 4, role: 'Cheerleader', present: true }),
      entry({ id: 5, role: 'Sonstiges', present: false })
    ];
    render(<SidelinePanel entries={entries} onToggle={vi.fn()} />);
    expect(screen.getByText('3 von 5 anwesend')).toBeInTheDocument();
    expect(screen.getByText('Anwesend')).toBeInTheDocument();
    expect(screen.getByText('Rolle')).toBeInTheDocument();
    expect(screen.getByText('Name')).toBeInTheDocument();
    expect(screen.getByText('Passnr')).toBeInTheDocument();
    expect(screen.getByLabelText(/Petra Physio \(Physio\)/)).toBeInTheDocument();
    expect(screen.getAllByText('424242').length).toBe(5);
    expect(screen.getAllByText('Trainer').length).toBeGreaterThan(0);
  });

  it('reports a toggle with the entry id', () => {
    const onToggle = vi.fn();
    render(
      <SidelinePanel entries={[entry({ id: 7 })]} onToggle={onToggle} />
    );
    fireEvent.click(screen.getByRole('checkbox'));
    expect(onToggle).toHaveBeenCalledWith(7);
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
    const checkbox = screen.getByRole('checkbox');
    expect(checkbox).toBeDisabled();
    // (b): a banned entry never renders or resubmits as ticked.
    expect(checkbox).not.toBeChecked();
    expect(
      screen.getByText(/Gesperrt bis 01.02.2030/)
    ).toBeInTheDocument();
  });
});
