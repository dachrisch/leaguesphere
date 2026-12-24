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
    // Replace the no-JS form instead of hiding it: author CSS gives the form
    // display:flex (overriding [hidden]) and a second input[name=q] in the
    // header breaks the mobile search sheet's single-field contract.
    fallback.remove();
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
