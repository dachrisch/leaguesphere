import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

// Self-hosted fonts: the field app must render without a network, so no
// Google Fonts CDN. Only the weights app.css uses are shipped, latin subset
// only — the UI is German.
import "@fontsource/barlow-condensed/latin-700.css";
import "@fontsource/barlow-condensed/latin-800.css";
import "@fontsource/inter/latin-400.css";
import "@fontsource/inter/latin-600.css";
import "@fontsource/inter/latin-700.css";

import { setLanguageProvider } from "ls-client";

import "./styles/tokens.css";
import "./styles/app.css";
import App from "./App";
import i18nReady from "./i18n/config";
import { registerServiceWorker } from "./serviceWorker";
import { initTheme } from "./theme";

const container = document.getElementById("scorecard-v2-app");

if (container === null) {
  throw new Error("Scorecard v2: #scorecard-v2-app is missing");
}

// Before the first paint: the template ships `data-theme="auto"`, this turns
// the saved choice into the concrete light/dark value and follows the OS.
initTheme();

// IIFE bundle: no top-level await, so render once the shared i18n is ready.
void i18nReady.then((i18n) => {
  // Every API call carries the active language, so the server answers in it.
  setLanguageProvider(() => i18n.language);

  createRoot(container).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
});

registerServiceWorker();
