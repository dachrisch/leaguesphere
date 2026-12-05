/**
 * Pins every event name the scorecard v1 entry sheets put on the wire, and
 * the labels and radio values they show, before the vocabulary switch
 * (Phase 8, stream V3d, dachrisch/leaguesphere#2730). Values are spelled out
 * on purpose: the switch must keep each byte.
 */
import React from 'react';
import {render, screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {Provider} from 'react-redux';
import {vi} from 'vitest';
import {testStore} from '../../../__tests__/Utils';
import GameEvent from '../GameEvent';
import Safety from '../Safety';
import Series from '../gameEvent/Series';
import Turnover from '../gameEvent/Turnover';

const lastCall = (mock) => mock.mock.calls[mock.mock.calls.length - 1];

describe('Series sheet', () => {
  const setup = () => {
    const update = vi.fn();
    render(<Series update={update} />);
    return update;
  };

  it('keeps its radio values and the Turnover label', () => {
    setup();
    expect(screen.getByRole('radio', {name: 'Turnover'})).toHaveAttribute('value', 'Turnover');
    expect(screen.getByRole('radio', {name: 'INT'})).toHaveAttribute('value', 'Interception');
    expect(screen.getByRole('radio', {name: '1st'})).toHaveAttribute('value', 'FirstDown');
  });

  it('sends a first down by default, for the team in possession', () => {
    const update = setup();
    expect(lastCall(update)).toEqual([{event: [{name: 'First Down', player: ''}]}, false]);
    expect(screen.getByPlaceholderText('First Down - Nummer optional')).toBeInTheDocument();
  });

  it('sends a turnover', async () => {
    const user = userEvent.setup();
    const update = setup();
    await user.click(screen.getByRole('radio', {name: 'Turnover'}));
    expect(lastCall(update)[0]).toEqual({event: [{name: 'Turnover'}]});
  });

  it('sends an interception against the opponent', async () => {
    const user = userEvent.setup();
    const update = setup();
    await user.click(screen.getByRole('radio', {name: 'INT'}));
    expect(lastCall(update)).toEqual([{event: [{name: 'Interception', player: ''}]}, true]);
    expect(screen.getByPlaceholderText('Interception - Nummer optional')).toBeInTheDocument();
  });

  it('returns to the first down', async () => {
    const user = userEvent.setup();
    const update = setup();
    await user.click(screen.getByRole('radio', {name: 'INT'}));
    await user.click(screen.getByRole('radio', {name: '1st'}));
    expect(lastCall(update)[0]).toEqual({event: [{name: 'First Down', player: ''}]});
  });
});

describe('Turnover sheet', () => {
  it('sends the turnover row', () => {
    const update = vi.fn();
    render(<Turnover update={update} />);
    expect(lastCall(update)).toEqual([{event: [{name: 'Turnover'}]}]);
  });
});

describe('Game event sheet', () => {
  const setup = () => {
    const update = vi.fn();
    render(
        <Provider store={testStore({configReducer: {penalties: []}})}>
          <GameEvent update={update} />
        </Provider>,
    );
    return update;
  };

  it('keeps its labels and radio values', () => {
    setup();
    expect(screen.getByRole('radio', {name: 'Strafe'})).toHaveAttribute('value', 'Penalty');
    expect(screen.getByRole('radio', {name: 'Zeit'})).toHaveAttribute('value', 'GameTime');
    expect(screen.getByRole('radio', {name: 'Safety'})).toHaveAttribute('value', 'Safety');
    expect(screen.getByRole('radio', {name: 'OT'})).toHaveAttribute('value', 'Overtime');
  });

  it('sends a penalty by default', () => {
    const update = setup();
    expect(lastCall(update)).toEqual([
      {event: [{name: 'Strafe', player: '', input: ''}]},
      false,
    ]);
  });

  it('sends the game clock', async () => {
    const user = userEvent.setup();
    const update = setup();
    await user.click(screen.getByRole('radio', {name: 'Zeit'}));
    expect(lastCall(update)[0]).toEqual({event: [{name: 'Spielzeit', input: ':'}]});
  });

  it('sends a two-point safety for the opponent', async () => {
    const user = userEvent.setup();
    const update = setup();
    await user.click(screen.getByRole('radio', {name: 'Safety'}));
    expect(lastCall(update)).toEqual([{event: [{name: 'Safety (+2)', player: ''}]}, true]);
  });

  it('sends the overtime try for the team in possession', async () => {
    const user = userEvent.setup();
    const update = setup();
    await user.click(screen.getByRole('radio', {name: 'OT'}));
    expect(lastCall(update)).toEqual([{event: [{name: 'Overtime', player: ''}]}, false]);
    expect(screen.getByPlaceholderText('Overtime - Trikotnummer')).toBeRequired();
  });

  it('returns to the penalty', async () => {
    const user = userEvent.setup();
    const update = setup();
    await user.click(screen.getByRole('radio', {name: 'OT'}));
    await user.click(screen.getByRole('radio', {name: 'Strafe'}));
    expect(lastCall(update)[0].event[0].name).toBe('Strafe');
  });
});

describe('Safety sheet', () => {
  it('keeps both point values and toggles between them', async () => {
    const user = userEvent.setup();
    const update = vi.fn();
    render(<Safety update={update} />);
    expect(screen.getByRole('radio', {name: '1'})).toHaveAttribute('value', 'Safety (+1)');
    expect(screen.getByRole('radio', {name: '2'})).toHaveAttribute('value', 'Safety (+2)');
    expect(lastCall(update)[0].event[0].name).toBe('Safety (+2)');

    await user.click(screen.getByRole('radio', {name: '1'}));
    expect(lastCall(update)[0].event[0].name).toBe('Safety (+1)');

    await user.click(screen.getByRole('radio', {name: '2'}));
    expect(lastCall(update)[0].event[0].name).toBe('Safety (+2)');
  });
});
