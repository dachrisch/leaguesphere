import React from 'react';
import {MemoryRouter} from 'react-router-dom';
import {render, screen, within} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {describe, expect, it, vi} from 'vitest';

import {Navbar} from '../Navbar';
import {BRAND_ASSETS} from '../../../brand';

const renderNavbar = ({
  isAuthenticated = false,
  user = null,
  logoutUser = vi.fn(),
  games,
  requestCount,
} = {}) =>
  render(
    <MemoryRouter>
      <Navbar
        auth={{isAuthenticated, user}}
        logoutUser={logoutUser}
        games={games}
        requestCount={requestCount}
      />
    </MemoryRouter>,
  );

describe('scorecard header', () => {
  it('shows the brand, search, help and sign-in to guests', () => {
    renderNavbar();

    const brand = screen.getByRole('link', {name: 'LeagueSphere Startseite'});
    expect(brand).toHaveAttribute('href', '/');
    const images = brand.querySelectorAll('img');
    expect(images).toHaveLength(2);
    expect(images[0]).toHaveAttribute('src', BRAND_ASSETS.markOnDark);
    expect(images[1]).toHaveAttribute('src', BRAND_ASSETS.wordmarkLight);

    const search = screen.getByRole('link', {name: 'Suche'});
    expect(search).toHaveAttribute('href', '/?search=1');
    const help = screen.getByRole('link', {name: 'Hilfe'});
    expect(help).toHaveAttribute('href', '/help/');
    const signIn = screen.getByRole('link', {name: 'Anmelden'});
    expect(signIn).toHaveAttribute('href', '/login');

    expect(screen.queryByRole('button', {name: 'Konto'})).not.toBeInTheDocument();
    expect(screen.queryByRole('link', {name: /Liveticker/})).not.toBeInTheDocument();
  });

  it('shows the avatar menu for signed-in users and logs out', async () => {
    const user = userEvent.setup();
    const logoutUser = vi.fn();
    renderNavbar({
      isAuthenticated: true,
      user: {username: 'admin'},
      logoutUser,
    });

    const trigger = screen.getByRole('button', {name: 'Konto'});
    expect(trigger).toHaveTextContent('AD');
    expect(trigger).toHaveAttribute('aria-expanded', 'false');

    await user.click(trigger);
    expect(trigger).toHaveAttribute('aria-expanded', 'true');
    const menu = screen.getByRole('dialog', {name: 'Konto'});
    expect(within(menu).getByText('admin')).toBeInTheDocument();
    expect(within(menu).getByRole('link', {name: 'Meine Zugänge'}))
      .toHaveAttribute('href', '/access/my/');
    expect(within(menu).getByRole('link', {name: 'Anfragen'}))
      .toHaveAttribute('href', '/access/inbox/');
    expect(within(menu).getByRole('combobox', {name: 'Sprache'}))
      .toBeInTheDocument();

    await user.click(within(menu).getByRole('button', {name: 'Abmelden'}));
    expect(logoutUser).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('shows the coral badge only when requests exist', () => {
    const {unmount} = renderNavbar({
      isAuthenticated: true,
      user: {username: 'admin'},
      requestCount: 3,
    });
    const trigger = screen.getByRole('button', {
      name: 'Konto, 3 offene Anfragen',
    });
    expect(within(trigger).getByText('3')).toBeInTheDocument();

    unmount();
    renderNavbar({
      isAuthenticated: true,
      user: {username: 'admin'},
      requestCount: 0,
    });
    expect(screen.getByRole('button', {name: 'Konto'})).toBeInTheDocument();
    expect(screen.queryByText('0')).not.toBeInTheDocument();
  });

  it('closes the account menu on Escape and returns focus', async () => {
    const user = userEvent.setup();
    renderNavbar({isAuthenticated: true, user: {username: 'admin'}});
    const trigger = screen.getByRole('button', {name: 'Konto'});

    await user.click(trigger);
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('dialog')).toBeInTheDocument();

    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(document.activeElement).toBe(trigger);
  });

  it('closes the account menu on an outside click but not inside', async () => {
    const user = userEvent.setup();
    renderNavbar({isAuthenticated: true, user: {username: 'admin'}});

    await user.click(screen.getByRole('button', {name: 'Konto'}));
    await user.click(screen.getByText('admin'));
    expect(screen.getByRole('dialog')).toBeInTheDocument();

    await user.click(document.body);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('shows the live pill only when a game is running', () => {
    const {unmount} = renderNavbar({
      isAuthenticated: true,
      user: {username: 'admin'},
      games: [
        {id: 1, status: 'Gestartet'},
        {id: 2, status: '1. Halbzeit'},
        {id: 3, status: 'Beendet'},
        {id: 4},
      ],
    });
    const pill = screen.getByRole('link', {
      name: 'Liveticker öffnen: 2 live',
    });
    expect(pill).toHaveAttribute('href', '/liveticker/');
    expect(pill).toHaveTextContent(/Live.*2/);

    unmount();
    renderNavbar({
      isAuthenticated: true,
      user: {username: 'admin'},
      games: [{id: 1, status: 'Beendet'}, {id: 2, status: ''}],
    });
    expect(screen.queryByRole('link', {name: /Liveticker/})).not.toBeInTheDocument();
  });
});
