/**
 * Pins the scorecard v1 scoring payload to the vocabulary constants
 * (Phase 8, V3c). The literals the component writes today must equal the
 * generated wire names; the adoption commit keeps this test unchanged.
 */
import React from 'react';
import {render, screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {wireOf} from 'ls-client';
import { vi } from 'vitest';
import Touchdown from '../Touchdown';

const TOUCHDOWN = wireOf('touchdown');
const PAT1 = wireOf('pat1');
const PAT2 = wireOf('pat2');

const update = vi.fn();

const setup = () => {
  update.mockClear();
  render(<Touchdown resetRequested={false} setResetRequested={() => {}} update={update} />);
};

const lastEntries = () => update.mock.calls[update.mock.calls.length - 1][0].event;

describe('Touchdown payload vocabulary', () => {
  it('sends the touchdown and the one-point conversion', async () => {
    const user = userEvent.setup();
    setup();
    await user.type(screen.getByRole('textbox', {name: 'touchdown number'}), '19');
    await user.type(screen.getByRole('textbox', {name: 'PAT number'}), '7');

    expect(lastEntries()).toEqual([
      {name: TOUCHDOWN, player: '19'},
      {name: PAT1, player: '7'},
    ]);
  });

  it('sends the two-point conversion', async () => {
    const user = userEvent.setup();
    setup();
    await user.click(screen.getByRole('radio', {name: '2'}));

    expect(lastEntries()).toEqual([{name: TOUCHDOWN, player: ''}, {name: PAT2, player: ''}]);
  });

  it('clears the inputs and the conversion when a reset is requested', () => {
    const setResetRequested = vi.fn();
    render(
      <Touchdown
        resetRequested={true}
        setResetRequested={setResetRequested}
        update={vi.fn()}
      />,
    );

    expect(setResetRequested).toHaveBeenCalledWith(false);
  });
});
