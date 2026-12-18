import "@testing-library/jest-dom/vitest";

// One i18n instance for every test: the German default the app had before
// extraction. A test that needs English changes the language itself.
import "./i18n/testConfig";

// jsdom has no matchMedia; the app asks it for the desktop keyboard shortcuts
// and the wide layout. Tests that need a specific answer stub it themselves.
if (typeof window.matchMedia !== "function") {
  window.matchMedia = (query: string) =>
    ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => undefined,
      removeListener: () => undefined,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      dispatchEvent: () => false,
    }) as MediaQueryList;
}
