// jest-dom adds custom jest matchers for asserting on DOM nodes.
// allows you to do things like:
// expect(element).toHaveTextContent(/react/i)
// learn more: https://github.com/testing-library/jest-dom
import '@testing-library/jest-dom/vitest';

// One i18n instance for every test: the German default the app had before
// extraction. A test that needs English changes the language itself.
import './i18n/testConfig';
