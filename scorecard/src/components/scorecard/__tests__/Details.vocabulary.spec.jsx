/**
 * Pins the possession decision of scorecard v1's Details before the
 * vocabulary switch (Phase 8, stream V3d, dachrisch/leaguesphere#2730): a
 * penalty, the game clock and a first down keep the team in possession;
 * every other row hands the ball over. The posted event names are pinned by
 * value.
 */
import React from 'react';
import {MemoryRouter as Router, Route, Routes} from 'react-router-dom';
import {Provider} from 'react-redux';
import {render, screen, within} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {vi} from 'vitest';
import {testStore} from '../../../__tests__/Utils';
import {apiGet, apiPost, apiPut} from '../../../actions/utils/api';
import {GAME_LOG_COMPLETE_GAME} from '../../../__tests__/testdata/gameLogData';
import {DETAILS_URL} from '../../common/urls';
import Details from '../Details';

vi.mock('../../../actions/utils/api');

const {home, away} = GAME_LOG_COMPLETE_GAME;

const setup = () => {
  for (const mock of [apiGet, apiPost, apiPut]) {
    mock.mockReset();
    mock.mockImplementation(() => () => {});
  }
  const store = testStore({
    gamesReducer: {
      gameLog: GAME_LOG_COMPLETE_GAME,
      deleteEntry: {__html: ''},
      gameSetup: {ctResult: '', direction: '', fhPossession: ''},
    },
    configReducer: {
      penalties: [{name: 'Fehlstart', subtext: 'DB/5', isPenaltyAgainstOpponent: false}],
    },
  });
  render(
      <Provider store={store}>
        <Router initialEntries={[{pathname: '/details', search: `?start=${away.id}`}]}>
          <Routes>
            <Route path={DETAILS_URL} element={<Details />} />
          </Routes>
        </Router>
      </Provider>,
  );
};

const teamRadio = (team) =>
  screen.getByRole('radio', {name: new RegExp(`\\b${team.name}\\b`)});

const save = (user) => user.click(screen.getByRole('button', {name: 'Eintrag speichern'}));

const entryForm = () =>
  within(screen.getByRole('button', {name: 'Eintrag speichern'}).closest('form'));

const posted = () => apiPost.mock.calls[0][1];

describe('Details possession by event name', () => {
  it('keeps possession after a first down', async () => {
    const user = userEvent.setup();
    setup();
    await save(user);
    expect(posted().event[0].name).toBe('First Down');
    expect(posted().team).toBe(away.id);
    expect(teamRadio(away)).toBeChecked();
  });

  it('keeps possession after the game clock', async () => {
    const user = userEvent.setup();
    setup();
    await user.click(screen.getByRole('radio', {name: 'Mehr...'}));
    await user.click(screen.getByRole('radio', {name: 'Zeit'}));
    await user.type(entryForm().getByPlaceholderText('Minuten'), '5');
    await user.type(entryForm().getByPlaceholderText('Sekunden'), '30');
    await save(user);
    expect(posted().event).toEqual([{name: 'Spielzeit', input: '5:30'}]);
    expect(teamRadio(away)).toBeChecked();
  });

  it('keeps possession after a penalty', async () => {
    const user = userEvent.setup();
    setup();
    await user.click(screen.getByRole('radio', {name: 'Mehr...'}));
    await user.type(screen.getByRole('textbox', {name: 'number'}), '8');
    await user.click(screen.getByText('Fehlstart'));
    await save(user);
    expect(posted().event).toEqual([{name: 'Strafe', player: '8', input: 'Fehlstart'}]);
    expect(teamRadio(away)).toBeChecked();
  });

  it('hands the ball over after a turnover', async () => {
    const user = userEvent.setup();
    setup();
    await user.click(screen.getByRole('radio', {name: 'Turnover'}));
    await save(user);
    expect(posted().event).toEqual([{name: 'Turnover'}]);
    expect(posted().team).toBe(away.id);
    expect(teamRadio(home)).toBeChecked();
  });
});
