import LivetickerApp from './components/LivetickerApp';
import i18nReady from './i18n/config';

import React, {StrictMode} from 'react';
import {createRoot} from 'react-dom/client';

const rootElement = document.getElementById('liveticker-app');

// IIFE bundle: no top-level await, so render once the shared i18n is ready.
i18nReady.then(() => {
  const root = createRoot(rootElement);
  root.render(
    <StrictMode>
      <LivetickerApp />
    </StrictMode>,
  );
});
