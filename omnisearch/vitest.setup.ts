import '@testing-library/jest-dom/vitest';
import { cleanup } from '@testing-library/react';
import { afterEach } from 'vitest';

afterEach(() => {
  cleanup();
  window.localStorage.clear();
  window.sessionStorage.clear();
  document.documentElement.lang = 'de';
  document.cookie = 'csrftoken=; Max-Age=0; Path=/';
  document.body.innerHTML = '';
});
