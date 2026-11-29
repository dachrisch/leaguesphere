import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import ChatWidget from './ChatWidget.jsx';

const config = {
  chatUrl: '/api/chat-agent/',
  pollUrlTemplate: '/api/chat-agent/0/',
  ticketDraftUrl: '/api/chat-agent/tickets/draft/',
  ticketConfirmTemplate: '/api/chat-agent/tickets/0/confirm/',
  ticketUndoTemplate: '/api/chat-agent/tickets/0/undo/',
  authenticated: '0',
};

describe('ChatWidget', () => {
  beforeEach(() => {
    global.fetch = vi.fn();
  });

  afterEach(() => {
    cleanup();
  });

  it('posts a question and renders the reply with its help link', async () => {
    global.fetch.mockResolvedValue({
      ok: true,
      json: async () => ({
        job_id: 1,
        stage: 'done',
        reply: 'Hier findest du die Anleitung',
        suggestions: [{ url: '/help/ergebnisse-erfassen/', title: 'Ergebnisse erfassen' }],
      }),
    });

    render(<ChatWidget config={config} />);
    fireEvent.change(screen.getByLabelText('Deine Frage'), {
      target: { value: 'Wie erfasse ich Ergebnisse?' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Fragen' }));

    await waitFor(() => expect(screen.getByText('Hier findest du die Anleitung')).toBeTruthy());
    expect(screen.getByText('Ergebnisse erfassen').getAttribute('href')).toBe(
      '/help/ergebnisse-erfassen/',
    );
  });

  it('hides ticket reporting from anonymous visitors', () => {
    render(<ChatWidget config={config} />);

    expect(screen.queryByText('Problem melden')).toBeNull();
  });

  it('offers ticket reporting to signed-in visitors', () => {
    render(<ChatWidget config={{ ...config, authenticated: '1' }} />);

    expect(screen.getByText('Problem melden')).toBeTruthy();
  });

  it('shows a sign-in link when the bot needs an authenticated user', async () => {
    global.fetch.mockResolvedValue({
      ok: true,
      json: async () => ({
        job_id: 2,
        stage: 'done',
        reply: 'Bitte melde dich an',
        login_url: '/login/?next=/help/',
        suggestions: [],
      }),
    });

    render(<ChatWidget config={config} />);
    fireEvent.change(screen.getByLabelText('Deine Frage'), {
      target: { value: 'mein team score heute' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Fragen' }));

    await waitFor(() => expect(screen.getByText('Anmelden und fortfahren')).toBeTruthy());
  });
});
