import { createRoot } from 'react-dom/client';
import { setLanguageProvider } from 'ls-client';

import { Omnisearch } from './Omnisearch';
import i18nReady, { normalizeLanguage } from './i18n/config';
import './styles.css';

const mount = document.getElementById('ls-omnisearch');

if (mount) {
  const endpoint = mount.dataset.endpoint || '/api/nav/search/';
  const fallback = mount.parentElement?.querySelector<HTMLElement>(
    '.ls-omnisearch-fallback'
  );
  if (fallback) {
    fallback.hidden = true;
    fallback.style.display = 'none';
  }
  setLanguageProvider(() =>
    normalizeLanguage(document.documentElement.lang)
  );
  i18nReady
    .catch(() => {})
    .then(() => {
      createRoot(mount).render(<Omnisearch endpoint={endpoint} />);
    });
}
