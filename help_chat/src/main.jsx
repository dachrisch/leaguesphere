import { createRoot } from 'react-dom/client';
import ChatWidget from './ChatWidget.jsx';
import { readWidgetConfig } from './config.js';
import i18nReady from './i18n/config.js';
import './styles.css';

const mount = document.getElementById('help-chat-react');
const config = readWidgetConfig();

if (mount && config) {
  // Render only once i18next is initialized so the first paint is translated.
  i18nReady.then(() => {
    createRoot(mount).render(<ChatWidget config={config} />);
  });
}
