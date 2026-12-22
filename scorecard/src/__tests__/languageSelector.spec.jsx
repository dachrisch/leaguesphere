import React from 'react';
import {Provider} from 'react-redux';
import {MemoryRouter} from 'react-router-dom';
import {render, screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {afterAll, describe, expect, it} from 'vitest';

import i18n from '../i18n/testConfig';
import Navbar from '../components/layout/Navbar';
import {testStore} from './Utils';

const renderNavbar = () =>
  render(
    <Provider
      store={testStore({
        authReducer: {isAuthenticated: false, user: null},
      })}
    >
      <MemoryRouter>
        <Navbar />
      </MemoryRouter>
    </Provider>,
  );

describe('scorecard language selector', () => {
  afterAll(async () => {
    await i18n.changeLanguage('de');
  });

  it('offers German and English on the page', () => {
    renderNavbar();

    const select = screen.getByRole('combobox', {name: 'Sprache'});
    expect(select).toHaveValue('de');
    expect(screen.getByRole('option', {name: /Deutsch/})).toBeInTheDocument();
    expect(screen.getByRole('option', {name: /Englisch/})).toBeInTheDocument();
  });

  it('switches the catalog language', async () => {
    renderNavbar();

    await userEvent.selectOptions(
      screen.getByRole('combobox', {name: 'Sprache'}),
      'en',
    );

    expect(
      await screen.findByRole('combobox', {name: 'Language'}),
    ).toBeInTheDocument();
    expect(screen.getByRole('option', {name: /German/})).toBeInTheDocument();
    expect(screen.getByRole('option', {name: /English/})).toBeInTheDocument();
  });
});
