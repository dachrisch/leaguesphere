import { createRoot } from 'react-dom/client';
import ChatWidget from './ChatWidget.jsx';

const mount = document.getElementById('help-chat-react');

if (mount) {
  createRoot(mount).render(<ChatWidget config={mount.dataset} />);
}
