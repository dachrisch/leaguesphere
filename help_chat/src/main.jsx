import { createRoot } from 'react-dom/client';
import ChatWidget from './ChatWidget.jsx';
import { readWidgetConfig } from './config.js';
import './styles.css';

const mount = document.getElementById('help-chat-react');
const config = readWidgetConfig();

if (mount && config) {
  createRoot(mount).render(<ChatWidget config={config} />);
}
