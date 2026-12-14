import { createRoot } from 'react-dom/client';
import ChatWidget from './ChatWidget.jsx';
import { readWidgetConfig } from './config.js';
import i18nReady from './i18n/config.js';
import './styles.css';

const mount = document.getElementById('help-chat-react');
const config = readWidgetConfig();

if (mount && config) {
  // A rejected init (e.g. a broken detector) must not leave the widget blank:
  // render anyway and keep the German source text as the last resort.
  i18nReady
    .catch(() => {})
    .then(() => {
      createRoot(mount).render(<ChatWidget config={config} />);
    });
}
