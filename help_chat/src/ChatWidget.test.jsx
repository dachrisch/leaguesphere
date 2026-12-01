import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import ChatWidget from './ChatWidget.jsx';

const config = {
  chatUrl: '/api/chat-agent/',
  pollUrlTemplate: '/api/chat-agent/0/',
  conversationUrlTemplate: '/api/chat-agent/conversations/0/',
  conversationCloseTemplate: '/api/chat-agent/conversations/0/close/',
  ticketDraftUrl: '/api/chat-agent/tickets/draft/',
  ticketConfirmTemplate: '/api/chat-agent/tickets/0/confirm/',
  ticketUndoTemplate: '/api/chat-agent/tickets/0/undo/',
  authenticated: '0',
  contextKey: '/help/',
};

function jsonResponse(data) {
  return Promise.resolve({ ok: true, json: async () => data });
}

function answerResponse(extra = {}) {
  return jsonResponse({
    job_id: 1,
    conversation_id: 7,
    stage: 'done',
    reply: 'Antwort',
    suggestions: [],
    ...extra,
  });
}

describe('ChatWidget', () => {
  beforeEach(() => {
    window.sessionStorage.clear();
    global.fetch = vi.fn(() => answerResponse());
  });

  afterEach(() => {
    cleanup();
  });

  function openDrawer() {
    render(<ChatWidget config={config} />);
    fireEvent.click(screen.getByLabelText('Hilfe-Chat öffnen'));
  }

  it('opens the drawer from the floating launcher', () => {
    openDrawer();

    expect(screen.getByLabelText('Deine Frage')).toBeTruthy();
  });

  it('keeps one conversation id across follow-up questions', async () => {
    openDrawer();
    const input = screen.getByLabelText('Deine Frage');

    fireEvent.change(input, { target: { value: 'Was ist die Scorecard?' } });
    fireEvent.click(screen.getByRole('button', { name: 'Fragen' }));
    await waitFor(() => expect(screen.getAllByText(/Antwort/).length).toBe(1));

    fireEvent.change(input, { target: { value: 'Wie erfasse ich einen Touchdown?' } });
    fireEvent.click(screen.getByRole('button', { name: 'Fragen' }));
    await waitFor(() => expect(screen.getAllByText(/Antwort/).length).toBe(2));

    const bodies = global.fetch.mock.calls
      .filter((call) => call[0] === config.chatUrl && call[1]?.method === 'POST')
      .map((call) => JSON.parse(call[1].body));
    expect(bodies[0].conversation_id).toBeUndefined();
    expect(bodies[1].conversation_id).toBe(7);
    expect(JSON.parse(window.sessionStorage.getItem('leaguesphere-chat-conversation')).id).toBe(7);
  });

  it('starts a new conversation and closes the old one', async () => {
    openDrawer();
    fireEvent.change(screen.getByLabelText('Deine Frage'), {
      target: { value: 'Was ist die Scorecard?' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Fragen' }));
    await waitFor(() => expect(screen.getAllByText(/Antwort/).length).toBe(1));

    fireEvent.click(screen.getByRole('button', { name: 'Neue Unterhaltung' }));

    await waitFor(() =>
      expect(window.sessionStorage.getItem('leaguesphere-chat-conversation')).toBeNull(),
    );
    expect(
      global.fetch.mock.calls.some((call) => String(call[0]).includes('/conversations/7/close/')),
    ).toBe(true);
  });

  it('restores an active conversation from session storage', async () => {
    window.sessionStorage.setItem(
      'leaguesphere-chat-conversation',
      JSON.stringify({ id: 7, context: '/help/' }),
    );
    global.fetch.mockImplementation((url) => {
      if (String(url).includes('/conversations/')) {
        return jsonResponse({
          state: 'active',
          turns: [
            { role: 'user', text: 'Frühere Frage', links: [] },
            { role: 'assistant', text: 'Frühere Antwort', links: [] },
          ],
        });
      }
      return answerResponse();
    });

    openDrawer();
    await waitFor(() => expect(screen.getByText('Frühere Antwort')).toBeTruthy());
  });

  it('renders a sign-in link returned by the bot', async () => {
    global.fetch.mockImplementation(() =>
      answerResponse({
        reply: 'Bitte melde dich an',
        login_url: '/login/?next=/help/',
      }),
    );

    openDrawer();
    fireEvent.change(screen.getByLabelText('Deine Frage'), {
      target: { value: 'mein team score heute' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Fragen' }));

    await waitFor(() =>
      expect(screen.getByText('Anmelden und fortfahren')).toBeTruthy(),
    );
  });

  it('shows a rolling football and a playful phrase while the job is pending', async () => {
    global.fetch.mockImplementation((url, options) =>
      options?.method === 'POST'
        ? jsonResponse({ job_id: 99, conversation_id: 7, stage: 'classify' })
        : new Promise(() => {}),
    );

    openDrawer();
    fireEvent.change(screen.getByLabelText('Deine Frage'), {
      target: { value: 'Was ist die Scorecard?' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Fragen' }));

    await waitFor(() =>
      expect(screen.getByText('Ball in Bewegung …')).toBeTruthy(),
    );
    expect(document.querySelector('.ls-chat-ball')).toBeTruthy();
  });

  it('stops polling when a job is gone instead of retrying 60 times', async () => {
    global.fetch.mockImplementation((url, options) => {
      if (options?.method === 'POST') {
        return jsonResponse({ job_id: 99, conversation_id: 7, stage: 'classify' });
      }
      return Promise.resolve({
        ok: false,
        json: async () => ({ error: 'not_found' }),
      });
    });

    openDrawer();
    fireEvent.change(screen.getByLabelText('Deine Frage'), {
      target: { value: 'Was ist die Scorecard?' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Fragen' }));

    await waitFor(() => expect(screen.getByText('Chat nicht verfügbar.')).toBeTruthy());
    const polls = global.fetch.mock.calls.filter(
      (call) => call[0] === config.pollUrlTemplate.replace('0', '99'),
    );
    expect(polls.length).toBe(1);
  });

  it('hides ticket reporting from anonymous visitors and shows it to signed-in visitors', () => {
    const { unmount } = render(<ChatWidget config={config} />);
    fireEvent.click(screen.getByLabelText('Hilfe-Chat öffnen'));
    expect(screen.queryByText('Problem melden')).toBeNull();
    unmount();

    render(<ChatWidget config={{ ...config, authenticated: '1' }} />);
    fireEvent.click(screen.getByLabelText('Hilfe-Chat öffnen'));
    expect(screen.getByText('Problem melden')).toBeTruthy();
  });
});
