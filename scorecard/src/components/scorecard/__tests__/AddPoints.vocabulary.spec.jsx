/**
 * Covers the point-sheet selections the vocabulary adoption touches
 * (Phase 8, V3c): the Touchdown and "Mehr..." branches.
 */
import React from 'react';
import {render, screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {Provider} from 'react-redux';
import {testStore} from '../../../__tests__/Utils';
import { vi } from 'vitest';
import AddPoints from '../AddPoints';

const setup = () => {
  render(
    <Provider store={testStore({gamesReducer: {deleteEntry: {}}})}>
      <AddPoints onSubmit={vi.fn()} />
    </Provider>,
  );
};

describe('AddPoints selections', () => {
  it('shows the touchdown sheet', async () => {
    const user = userEvent.setup();
    setup();

    await user.click(screen.getByRole('radio', {name: 'Touchdown'}));

    expect(screen.getByPlaceholderText('Trikotnummer TD')).toBeInTheDocument();
  });

  it('returns to the series sheet', async () => {
    const user = userEvent.setup();
    setup();

    await user.click(screen.getByRole('radio', {name: 'Touchdown'}));
    await user.click(screen.getByRole('radio', {name: 'Serie'}));

    expect(
      screen.getByPlaceholderText('First Down - Nummer optional'),
    ).toBeInTheDocument();
  });

  it('shows the game-event sheet', async () => {
    const user = userEvent.setup();
    setup();

    await user.click(screen.getByRole('radio', {name: 'Mehr...'}));

    expect(screen.getByRole('radio', {name: 'OT'})).toBeInTheDocument();
  });
});
