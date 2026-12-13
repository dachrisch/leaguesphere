import { DEFAULT_LOGIN_URL, readLoginUrl } from './loginUrl';

describe('readLoginUrl', () => {
  it('reads the route the host template renders', () => {
    expect(readLoginUrl({ __LS_LOGIN_URL__: '/anmelden/' })).toBe('/anmelden/');
  });

  it('falls back when the page carries no route', () => {
    expect(readLoginUrl({})).toBe(DEFAULT_LOGIN_URL);
    expect(readLoginUrl({ __LS_LOGIN_URL__: '' })).toBe(DEFAULT_LOGIN_URL);
  });

  it('falls back to the route the URLconf serves', () => {
    expect(DEFAULT_LOGIN_URL).toBe('/login/');
  });
});
