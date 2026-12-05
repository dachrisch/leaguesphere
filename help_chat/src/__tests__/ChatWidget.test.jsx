import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import ChatWidget, {
  STORAGE_KEY,
  THINKING_PHRASES,
  approvedLinks,
  isApprovedHref,
} from '../ChatWidget.jsx';

const BASE_CONFIG = {
  conversationsUrl: '/api/chat/conversations/',
  conversationUrlTemplate: '/api/chat/conversations/0/',
  messageUrlTemplate: '/api/chat/conversations/0/messages/',
  closeUrlTemplate: '/api/chat/conversations/0/close/',
  jobUrlTemplate: '/api/chat/jobs/0/',
  authenticated: true,
  pollMaxAttempts: 3,
  pollBaseDelayMs: 1,
  pollMaxDelayMs: 2,
};

function jsonResponse(data, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => data,
  };
}

function openChat() {
  fireEvent.click(screen.getByRole('button', { name: 'Hilfe-Chat öffnen' }));
}

function ask(text) {
  fireEvent.change(screen.getByLabelText('Deine Frage'), {
    target: { value: text },
  });
  fireEvent.click(screen.getByRole('button', { name: /Senden/ }));
}

function messageUrl(id) {
  return `/api/chat/conversations/${id}/messages/`;
}

function jobUrl(id) {
  return `/api/chat/jobs/${id}/`;
}

describe('ChatWidget', () => {
  let fetchMock;

  beforeEach(() => {
    fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it('opens a dialog, focuses the composer and closes on Escape', async () => {
    render(<ChatWidget config={BASE_CONFIG} />);

    const launcher = screen.getByRole('button', {
      name: 'Hilfe-Chat öffnen',
    });
    expect(launcher).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    openChat();

    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.getByLabelText('Deine Frage')).toHaveFocus();
    expect(launcher).toHaveAttribute('aria-expanded', 'true');

    fireEvent.keyDown(document, { key: 'Escape' });

    await waitFor(() =>
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument(),
    );
    expect(launcher).toHaveFocus();
  });

  it('closes with the header button and restores launcher focus', async () => {
    render(<ChatWidget config={BASE_CONFIG} />);
    openChat();

    fireEvent.click(screen.getByRole('button', { name: 'Chat schließen' }));

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: 'Hilfe-Chat öffnen' }),
    ).toHaveFocus();
  });

  it('fills a starter and sends it with Enter, but not Shift+Enter', async () => {
    fetchMock.mockImplementation(async (url, init) => {
      if (url === BASE_CONFIG.conversationsUrl && init.method === 'POST') {
        return jsonResponse({ conversation_id: 7 }, 201);
      }
      if (url === messageUrl(7) && init.method === 'POST') {
        const { message } = JSON.parse(init.body);
        return jsonResponse(
          { job_id: 11, stage: 'done', reply: `Antwort: ${message}` },
          202,
        );
      }
      return jsonResponse({ error: 'not_found' }, 404);
    });

    render(<ChatWidget config={BASE_CONFIG} />);
    openChat();

    fireEvent.click(
      screen.getByRole('button', { name: 'Wie erfasse ich Ergebnisse?' }),
    );
    const input = screen.getByLabelText('Deine Frage');
    expect(input).toHaveValue('Wie erfasse ich Ergebnisse?');

    fireEvent.keyDown(input, { key: 'Enter', shiftKey: true });
    expect(fetchMock).not.toHaveBeenCalled();

    fireEvent.keyDown(input, { key: 'Enter' });

    expect(
      await screen.findByText('Antwort: Wie erfasse ich Ergebnisse?'),
    ).toBeInTheDocument();
  });

  it('replaces a stale conversation and resends once', async () => {
    window.sessionStorage.setItem(STORAGE_KEY, '7');
    let conversationCreations = 0;
    fetchMock.mockImplementation(async (url, init) => {
      if (url === '/api/chat/conversations/7/' && init.method === 'GET') {
        return jsonResponse({
          conversation_id: 7,
          state: 'active',
          turns: [{ role: 'user', text: 'Alte Frage' }],
        });
      }
      if (url === messageUrl(7) && init.method === 'POST') {
        return jsonResponse({ error: 'conversation_closed' }, 409);
      }
      if (url === BASE_CONFIG.conversationsUrl && init.method === 'POST') {
        conversationCreations += 1;
        return jsonResponse({ conversation_id: 8 }, 201);
      }
      if (url === messageUrl(8) && init.method === 'POST') {
        return jsonResponse(
          { job_id: 12, stage: 'done', reply: 'Neue Antwort' },
          202,
        );
      }
      return jsonResponse({ error: 'not_found' }, 404);
    });

    render(<ChatWidget config={BASE_CONFIG} />);
    openChat();
    await screen.findByText('Alte Frage');

    ask('Neue Frage');

    expect(await screen.findByText('Neue Antwort')).toBeInTheDocument();
    expect(conversationCreations).toBe(1);
    expect(window.sessionStorage.getItem(STORAGE_KEY)).toBe('8');
  });

  it('shows an error when the chat endpoint is unreachable', async () => {
    fetchMock.mockRejectedValue(new Error('offline'));

    render(<ChatWidget config={BASE_CONFIG} />);
    openChat();
    ask('Frage');

    expect(
      await screen.findByText(/gerade nicht erreichbar/),
    ).toBeInTheDocument();
  });

  it('says so when the user is rate limited', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ error: 'rate_limited' }, 429));

    render(<ChatWidget config={BASE_CONFIG} />);
    openChat();
    ask('Frage');

    expect(
      await screen.findByText(/sehr viele Fragen gestellt/),
    ).toBeInTheDocument();
  });

  it('creates one conversation and reuses it for follow-ups', async () => {
    let conversationCreations = 0;
    let messageCalls = 0;
    fetchMock.mockImplementation(async (url, init) => {
      if (url === BASE_CONFIG.conversationsUrl && init.method === 'POST') {
        conversationCreations += 1;
        return jsonResponse({ conversation_id: 7 }, 201);
      }
      if (url === messageUrl(7) && init.method === 'POST') {
        messageCalls += 1;
        const { message } = JSON.parse(init.body);
        return jsonResponse(
          {
            job_id: 10 + messageCalls,
            conversation_id: 7,
            stage: 'done',
            reply: `Antwort: ${message}`,
            suggestions: [],
          },
          202,
        );
      }
      return jsonResponse({ error: 'not_found' }, 404);
    });

    render(<ChatWidget config={BASE_CONFIG} />);
    openChat();
    ask('Erste Frage');

    expect(await screen.findByText('Antwort: Erste Frage')).toBeInTheDocument();
    expect(conversationCreations).toBe(1);
    expect(window.sessionStorage.getItem(STORAGE_KEY)).toBe('7');

    ask('Zweite Frage');

    expect(await screen.findByText('Antwort: Zweite Frage')).toBeInTheDocument();
    expect(conversationCreations).toBe(1);
    expect(messageCalls).toBe(2);
    expect(fetchMock).toHaveBeenCalledWith(
      messageUrl(7),
      expect.objectContaining({ method: 'POST' }),
    );
  });

  it('restores an active conversation with its links and no polling', async () => {
    window.sessionStorage.setItem(STORAGE_KEY, '7');
    fetchMock.mockImplementation(async (url) => {
      if (url === BASE_CONFIG.conversationUrlTemplate.replace('0', '7')) {
        return jsonResponse({
          conversation_id: 7,
          state: 'active',
          turns: [
            { role: 'user', text: 'Alte Frage' },
            {
              role: 'assistant',
              text: 'Alte Antwort',
              suggestions: [
                { title: 'Spieltage', url: '/help/spieltage/' },
              ],
              login_url: '/accounts/login/?next=/help/',
            },
          ],
          pending_job: null,
        });
      }
      return jsonResponse({ error: 'not_found' }, 404);
    });

    render(<ChatWidget config={BASE_CONFIG} />);
    openChat();

    expect(await screen.findByText('Alte Frage')).toBeInTheDocument();
    expect(screen.getByText('Alte Antwort')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Spieltage' })).toHaveAttribute(
      'href',
      '/help/spieltage/',
    );
    expect(
      screen.getByRole('link', { name: /Anmelden und fortfahren/ }),
    ).toHaveAttribute('href', '/accounts/login/?next=/help/');
    expect(screen.queryByText(THINKING_PHRASES[0])).not.toBeInTheDocument();
    expect(window.sessionStorage.getItem(STORAGE_KEY)).toBe('7');
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/chat/conversations/7/',
      expect.any(Object),
    );
  });

  it('restores a pending job and shows the spinner', async () => {
    window.sessionStorage.setItem(STORAGE_KEY, '7');
    fetchMock.mockImplementation(async (url) => {
      if (url === '/api/chat/conversations/7/') {
        return jsonResponse({
          conversation_id: 7,
          state: 'active',
          turns: [{ role: 'user', text: 'Alte Frage' }],
          pending_job: { job_id: 11, state: 'queued' },
        });
      }
      if (url === jobUrl(11)) return new Promise(() => {});
      return jsonResponse({ error: 'not_found' }, 404);
    });

    render(<ChatWidget config={BASE_CONFIG} />);
    openChat();

    expect(await screen.findByText('Alte Frage')).toBeInTheDocument();
    expect(screen.getByText(THINKING_PHRASES[0])).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      jobUrl(11),
      expect.objectContaining({ method: 'GET' }),
    );
    expect(window.sessionStorage.getItem(STORAGE_KEY)).toBe('7');
  });

  it('resumes polling for a restored pending job and renders the answer', async () => {
    window.sessionStorage.setItem(STORAGE_KEY, '7');
    let jobCalls = 0;
    fetchMock.mockImplementation(async (url) => {
      if (url === '/api/chat/conversations/7/') {
        return jsonResponse({
          conversation_id: 7,
          state: 'active',
          turns: [{ role: 'user', text: 'Alte Frage' }],
          pending_job: { job_id: 11, state: 'running' },
        });
      }
      if (url === jobUrl(11)) {
        jobCalls += 1;
        if (jobCalls === 1) return jsonResponse({ stage: 'running' });
        return jsonResponse({
          stage: 'done',
          reply: 'Antwort nach Reload',
          suggestions: [{ title: 'Spieltage', url: '/help/spieltage/' }],
        });
      }
      return jsonResponse({ error: 'not_found' }, 404);
    });

    render(<ChatWidget config={BASE_CONFIG} />);
    openChat();

    expect(await screen.findByText('Alte Frage')).toBeInTheDocument();
    expect(
      await screen.findByText('Antwort nach Reload'),
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Spieltage' })).toHaveAttribute(
      'href',
      '/help/spieltage/',
    );
    expect(jobCalls).toBe(2);
  });

  it('forgets a stored conversation when it is closed or gone', async () => {
    window.sessionStorage.setItem(STORAGE_KEY, '7');
    fetchMock.mockResolvedValue(
      jsonResponse({ conversation_id: 7, state: 'closed', turns: [] }),
    );

    render(<ChatWidget config={BASE_CONFIG} />);

    await waitFor(() =>
      expect(window.sessionStorage.getItem(STORAGE_KEY)).toBeNull(),
    );
  });

  it('polls a queued job and renders the app-approved links', async () => {
    let pollCount = 0;
    fetchMock.mockImplementation(async (url, init) => {
      if (url === BASE_CONFIG.conversationsUrl && init.method === 'POST') {
        return jsonResponse({ conversation_id: 7 }, 201);
      }
      if (url === messageUrl(7) && init.method === 'POST') {
        return jsonResponse(
          { job_id: 11, conversation_id: 7, stage: 'queued' },
          202,
        );
      }
      if (url === jobUrl(11)) {
        pollCount += 1;
        if (pollCount === 1) return jsonResponse({ stage: 'running' });
        return jsonResponse({
          stage: 'done',
          reply: 'Hier ist die Anleitung.',
          suggestions: [
            {
              slug: 'ergebnisse-erfassen',
              title: 'Ergebnisse erfassen',
              url: '/help/ergebnisse-erfassen/',
            },
          ],
        });
      }
      return jsonResponse({ error: 'not_found' }, 404);
    });

    render(<ChatWidget config={BASE_CONFIG} />);
    openChat();
    ask('Wie erfasse ich Ergebnisse?');

    expect(await screen.findByText('Hier ist die Anleitung.')).toBeInTheDocument();
    expect(pollCount).toBe(2);
    expect(
      screen.getByRole('link', { name: /Ergebnisse erfassen/ }),
    ).toHaveAttribute('href', '/help/ergebnisse-erfassen/');
  });

  it('shows an error when the job fails', async () => {
    fetchMock.mockImplementation(async (url, init) => {
      if (url === BASE_CONFIG.conversationsUrl && init.method === 'POST') {
        return jsonResponse({ conversation_id: 7 }, 201);
      }
      if (url === messageUrl(7) && init.method === 'POST') {
        return jsonResponse({ job_id: 11, stage: 'queued' }, 202);
      }
      if (url === jobUrl(11)) return jsonResponse({ stage: 'failed' });
      return jsonResponse({ error: 'not_found' }, 404);
    });

    render(<ChatWidget config={BASE_CONFIG} />);
    openChat();
    ask('Frage');

    expect(
      await screen.findByText(/konnte nicht erstellt werden/),
    ).toBeInTheDocument();
  });

  it('retries transient polling errors and then reports failure', async () => {
    let jobCalls = 0;
    fetchMock.mockImplementation(async (url, init) => {
      if (url === BASE_CONFIG.conversationsUrl && init.method === 'POST') {
        return jsonResponse({ conversation_id: 7 }, 201);
      }
      if (url === messageUrl(7) && init.method === 'POST') {
        return jsonResponse({ job_id: 11, stage: 'queued' }, 202);
      }
      if (url === jobUrl(11)) {
        jobCalls += 1;
        return jsonResponse({ error: 'server_error' }, 500);
      }
      return jsonResponse({ error: 'not_found' }, 404);
    });

    render(<ChatWidget config={BASE_CONFIG} />);
    openChat();
    ask('Frage');

    expect(
      await screen.findByText(/gerade nicht erreichbar/),
    ).toBeInTheDocument();
    expect(jobCalls).toBe(3);
  });

  it('stops polling after the bounded wait budget', async () => {
    fetchMock.mockImplementation(async (url, init) => {
      if (url === BASE_CONFIG.conversationsUrl && init.method === 'POST') {
        return jsonResponse({ conversation_id: 7 }, 201);
      }
      if (url === messageUrl(7) && init.method === 'POST') {
        return jsonResponse({ job_id: 11, stage: 'queued' }, 202);
      }
      if (url === jobUrl(11)) return jsonResponse({ stage: 'running' });
      return jsonResponse({ error: 'not_found' }, 404);
    });

    render(<ChatWidget config={BASE_CONFIG} />);
    openChat();
    ask('Frage');

    expect(
      await screen.findByText(/dauert zu lange/, {}, { timeout: 2000 }),
    ).toBeInTheDocument();
  });

  it('cycles the football spinner phrases while waiting', async () => {
    vi.useFakeTimers();
    fetchMock.mockImplementation(async (url, init) => {
      if (url === BASE_CONFIG.conversationsUrl && init.method === 'POST') {
        return jsonResponse({ conversation_id: 7 }, 201);
      }
      if (url === messageUrl(7) && init.method === 'POST') {
        return jsonResponse({ job_id: 11, stage: 'queued' }, 202);
      }
      if (url === jobUrl(11)) return new Promise(() => {});
      return jsonResponse({ error: 'not_found' }, 404);
    });

    render(<ChatWidget config={BASE_CONFIG} />);
    openChat();
    ask('Frage');

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(screen.getByText(THINKING_PHRASES[0])).toBeInTheDocument();

    await act(async () => {
      vi.advanceTimersByTime(1800);
    });

    expect(screen.getByText(THINKING_PHRASES[1])).toBeInTheDocument();
  });

  it('closes the conversation and clears history for a new conversation', async () => {
    window.sessionStorage.setItem(STORAGE_KEY, '7');
    let closeCalls = 0;
    fetchMock.mockImplementation(async (url, init) => {
      if (url === '/api/chat/conversations/7/' && init.method === 'GET') {
        return jsonResponse({
          conversation_id: 7,
          state: 'active',
          turns: [{ role: 'assistant', text: 'Alte Antwort' }],
        });
      }
      if (url === '/api/chat/conversations/7/close/' && init.method === 'POST') {
        closeCalls += 1;
        return jsonResponse({ state: 'closed' });
      }
      return jsonResponse({ error: 'not_found' }, 404);
    });

    render(<ChatWidget config={BASE_CONFIG} />);
    openChat();
    await screen.findByText('Alte Antwort');

    fireEvent.click(
      screen.getByRole('button', { name: 'Neue Unterhaltung' }),
    );

    await waitFor(() =>
      expect(screen.queryByText('Alte Antwort')).not.toBeInTheDocument(),
    );
    expect(screen.getByText(/Frag mich rund um LeagueSphere/)).toBeInTheDocument();
    expect(screen.getByText(/externen KI-Dienst/)).toBeInTheDocument();
    expect(window.sessionStorage.getItem(STORAGE_KEY)).toBeNull();
    expect(closeCalls).toBe(1);
  });

  it('never renders raw model HTML and drops unsafe links', async () => {
    fetchMock.mockImplementation(async (url, init) => {
      if (url === BASE_CONFIG.conversationsUrl && init.method === 'POST') {
        return jsonResponse({ conversation_id: 7 }, 201);
      }
      if (url === messageUrl(7) && init.method === 'POST') {
        return jsonResponse(
          {
            job_id: 11,
            stage: 'done',
            reply: '<img src=x onerror="alert(1)">',
            login_url: '/accounts/login/?next=/help/',
            suggestions: [
              { title: 'Gut', url: '/help/gut/' },
              { title: 'Böse', url: 'javascript:alert(1)' },
            ],
          },
          202,
        );
      }
      return jsonResponse({ error: 'not_found' }, 404);
    });

    render(<ChatWidget config={BASE_CONFIG} />);
    openChat();
    ask('Frage');

    expect(
      await screen.findByText('<img src=x onerror="alert(1)">'),
    ).toBeInTheDocument();
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Gut' })).toHaveAttribute(
      'href',
      '/help/gut/',
    );
    expect(screen.queryByText('Böse')).not.toBeInTheDocument();
    expect(
      screen.getByRole('link', { name: /Anmelden und fortfahren/ }),
    ).toHaveAttribute('href', '/accounts/login/?next=/help/');
  });
});

describe('isApprovedHref', () => {
  const origin = 'https://leaguesphere.app';

  it('accepts same-origin paths only', () => {
    expect(isApprovedHref('/help/spieltage/', origin)).toBe(true);
    expect(isApprovedHref('//evil.example/x', origin)).toBe(false);
    expect(isApprovedHref('/\\evil.example/x', origin)).toBe(false);
    expect(isApprovedHref('https://evil.example/', origin)).toBe(false);
    expect(isApprovedHref(42, origin)).toBe(false);
  });

  it('refuses a path that cannot be resolved', () => {
    expect(isApprovedHref('/x', 'not a url')).toBe(false);
  });

  it('uses the page origin by default', () => {
    expect(isApprovedHref('/help/')).toBe(true);
  });
});

describe('approvedLinks', () => {
  it('only keeps safe app links with a label', () => {
    expect(
      approvedLinks({
        login_url: '//evil.example/',
        suggestions: [
          null,
          'nope',
          { title: '', url: '/help/leer/' },
          { title: 'Gut', url: '/help/gut/' },
          { title: 'Gut doppelt', url: '/help/gut/' },
        ],
      }),
    ).toEqual([{ url: '/help/gut/', label: 'Gut', icon: 'journal-text' }]);
  });
});
