import { createRoot } from 'react-dom/client';
import ChatWidget from './ChatWidget.jsx';
import { getWidgetConfig } from './config.js';

const mount = document.getElementById('help-chat-react');

if (mount) {
  createRoot(mount).render(<ChatWidget config={getWidgetConfig()} />);
}
