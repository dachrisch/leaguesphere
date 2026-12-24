import { afterEach, describe, expect, it, vi } from 'vitest';

import { readCsrfToken, submitPostForm } from '../csrf';

describe('csrf and POST forms', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    document.body.innerHTML = '';
  });

  it('reads the token from a form input first', () => {
    document.body.innerHTML =
      '<form><input type="hidden" name="csrfmiddlewaretoken" value="from-input"></form>';
    document.cookie = 'csrftoken=cookie-token; Path=/';
    expect(readCsrfToken()).toBe('from-input');
  });

  it('falls back to the csrftoken cookie and to an empty string', () => {
    expect(readCsrfToken()).toBe('');
    document.cookie = 'csrftoken=cookie-token; Path=/';
    expect(readCsrfToken()).toBe('cookie-token');
    expect(
      readCsrfToken({
        cookie: 'other=1; csrftoken=abc',
        querySelector: () => null,
      } as unknown as Document)
    ).toBe('abc');
  });

  it('submits a POST form with the CSRF input and removes it afterwards', () => {
    document.body.innerHTML =
      '<form><input type="hidden" name="csrfmiddlewaretoken" value="token-1"></form>';
    let checked = false;
    const submit = vi
      .spyOn(HTMLFormElement.prototype, 'submit')
      .mockImplementation(function (this: HTMLFormElement) {
        expect(this.method).toBe('post');
        expect(this.getAttribute('action')).toBe('/logout/');
        const token = this.querySelector<HTMLInputElement>(
          'input[name="csrfmiddlewaretoken"]'
        );
        expect(token?.value).toBe('token-1');
        checked = true;
      });

    submitPostForm('/logout/');

    expect(submit).toHaveBeenCalledTimes(1);
    expect(checked).toBe(true);
    expect(document.querySelector('form[action="/logout/"]')).toBeNull();
  });
});
