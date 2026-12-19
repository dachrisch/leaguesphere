import React from 'react';
import ReactDOM from 'react-dom/client';
import { setLanguageProvider } from 'ls-client';
import App from './App';
import i18nReady from './i18n/config';
// import reportWebVitals from './reportWebVitals';

const root = ReactDOM.createRoot(
  document.getElementById('passcheck') as HTMLElement
);
const debug = false;
// The IIFE bundle has no top-level await: render once the shared i18n is ready.
void i18nReady.then((i18n) => {
  // Every API call carries the active language, so the server answers in it.
  setLanguageProvider(() => i18n.language);
  if (debug) {
    root.render(<App />);
  } else {
    root.render(
      <React.StrictMode>
        <App />
      </React.StrictMode>
    );
  }
});

// If you want to start measuring performance in your app, pass a function
// to log results (for example: reportWebVitals(console.log))
// or send to an analytics endpoint. Learn more: https://bit.ly/CRA-vitals
// reportWebVitals();
