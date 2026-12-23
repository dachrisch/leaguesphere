import React from 'react';
import {MemoryRouter} from 'react-router-dom';
import {render, screen, within} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {afterAll, describe, expect, it, vi} from 'vitest';

import i18n from '../i18n/testConfig';
import {Navbar} from '../components/layout/Navbar';

const renderNavbar = () =>
  render(
    <MemoryRouter>
      <Navbar
        auth={{isAuthenticated: true, user: {username: 'admin'}}}
        logoutUser={vi.fn()}
      />
    </MemoryRouter>,
  );

const openAccountMenu = async () => {
  await userEvent.click(screen.getByRole('button', {name: 'Konto'}));
  return screen.getByRole('dialog', {name: 'Konto'});
};

describe('scorecard language selector', () => {
  afterAll(async () => {
    await i18n.changeLanguage('de');
  });

  it('offers German and English in the account menu', async () => {
    renderNavbar();
    const menu = await openAccountMenu();

    const select = within(menu).getByRole('combobox', {name: 'Sprache'});
    expect(select).toHaveValue('de');
    expect(within(menu).getByRole('option', {name: /Deutsch/}))
      .toBeInTheDocument();
    expect(within(menu).getByRole('option', {name: /Englisch/}))
      .toBeInTheDocument();
  });

  it('switches the catalog language', async () => {
    renderNavbar();
    const menu = await openAccountMenu();

    await userEvent.selectOptions(
      within(menu).getByRole('combobox', {name: 'Sprache'}),
      'en',
    );

    expect(
      await screen.findByRole('combobox', {name: 'Language'}),
    ).toBeInTheDocument();
    expect(screen.getByRole('option', {name: /German/})).toBeInTheDocument();
    expect(screen.getByRole('option', {name: /English/})).toBeInTheDocument();
  });
});
