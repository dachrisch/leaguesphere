import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import ChatWidget from '../ChatWidget.jsx';
import TicketReport, { isIssueUrl } from '../TicketReport.jsx';

const ISSUE = 'https://github.com/dachrisch/leaguesphere/issues/42';
const DRAFT = {
  draft_id: 5,
  title: 'Speichern geht nicht',
  body: 'Der Knopf tut nichts.',
  payload_hash: 'hash',
  warnings: ['Keine persönlichen Daten.'],
  confirm_url: '/api/chat/ticket-drafts/5/confirm/',
  duplicates_url: '/api/chat/ticket-drafts/5/duplicates/',
  undo_url: '/api/chat/ticket-runs/5/undo/',
};

function jsonResponse(data, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => data,
  };
}

function fillForm() {
  fireEvent.change(screen.getByLabelText('Art'), {
    target: { value: 'feature' },
  });
  fireEvent.change(screen.getByLabelText('Titel'), {
    target: { value: ' Speichern geht nicht ' },
  });
  fireEvent.change(screen.getByLabelText('Was ist passiert?'), {
    target: { value: 'Der Knopf tut nichts.' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'Entwurf prüfen' }));
}

function sent(fetchMock, index) {
  return JSON.parse(fetchMock.mock.calls[index][1].body);
}

describe('isIssueUrl', () => {
  it('accepts GitHub issue links only', () => {
    expect(isIssueUrl(ISSUE)).toBe(true);
    expect(isIssueUrl('https://evil.example/issues/1')).toBe(false);
    expect(isIssueUrl('javascript:alert(1)')).toBe(false);
    expect(isIssueUrl(null)).toBe(false);
  });
});

describe('TicketReport', () => {
  let fetchMock;

  beforeEach(() => {
    fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('drafts, shows duplicates, publishes and undoes', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse(DRAFT, 201))
      .mockResolvedValueOnce(
        jsonResponse({
          matches: [
            { number: '7', title: 'Ähnlich', url: ISSUE },
            { number: '8', title: 'Fremd', url: 'https://evil.example/8' },
          ],
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({ issue_number: '42', issue_url: ISSUE }, 201),
      )
      .mockResolvedValueOnce(jsonResponse({ state: 'undone' }));
    render(
      <TicketReport conversationId={3} draftUrl="/api/chat/ticket-drafts/" />,
    );

    fillForm();

    expect(await screen.findByText('Speichern geht nicht')).toBeInTheDocument();
    expect(sent(fetchMock, 0)).toEqual({
      category: 'feature',
      title: 'Speichern geht nicht',
      body: 'Der Knopf tut nichts.',
      conversation_id: 3,
    });
    expect(screen.getByText('Keine persönlichen Daten.')).toBeInTheDocument();
    const similar = await screen.findByText('#7 Ähnlich');
    expect(similar.closest('a')).toHaveAttribute('href', ISSUE);
    expect(screen.getByText('#8 Fremd').closest('a')).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: 'Veröffentlichen' }));
    expect(await screen.findByText('#42')).toHaveAttribute('href', ISSUE);
    expect(fetchMock.mock.calls[2][0]).toBe(DRAFT.confirm_url);
    expect(sent(fetchMock, 2)).toEqual({ payload_hash: 'hash', confirm: true });

    fireEvent.click(screen.getByRole('button', { name: 'Rückgängig machen' }));
    expect(
      await screen.findByText('Die Meldung wurde geschlossen.'),
    ).toBeInTheDocument();
    expect(fetchMock.mock.calls[3][0]).toBe(DRAFT.undo_url);
  });

  it('keeps the draft id when the user edits, and says when search fails', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse(DRAFT, 201))
      .mockResolvedValueOnce(jsonResponse({ error: 'search_failed' }, 502))
      .mockResolvedValueOnce(jsonResponse(DRAFT, 200))
      .mockResolvedValueOnce(jsonResponse({ matches: [] }));
    render(<TicketReport draftUrl="/api/chat/ticket-drafts/" />);

    fillForm();
    expect(
      await screen.findByText(/Suche nach ähnlichen Meldungen ist gerade/),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Bearbeiten' }));
    fireEvent.click(screen.getByRole('button', { name: 'Entwurf prüfen' }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(4));
    expect(sent(fetchMock, 2).draft_id).toBe(5);
    expect(sent(fetchMock, 2).conversation_id).toBeUndefined();
  });

  it('maps known errors and falls back for the rest', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse({ error: 'rate_limited' }, 429))
      .mockResolvedValueOnce(jsonResponse({ error: 'boom' }, 500));
    render(<TicketReport draftUrl="/api/chat/ticket-drafts/" />);

    fillForm();
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'genug Meldungen',
    );
    fireEvent.click(screen.getByRole('button', { name: 'Entwurf prüfen' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Der Entwurf konnte nicht erstellt werden.',
    );
  });

  it('reports a failed publish and a failed undo', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse(DRAFT, 201))
      .mockResolvedValueOnce(jsonResponse({ matches: [] }))
      .mockResolvedValueOnce(jsonResponse({ error: 'github_error' }, 502))
      .mockResolvedValueOnce(
        jsonResponse({ issue_number: '42', issue_url: 'https://evil.example/' }),
      )
      .mockResolvedValueOnce(
        jsonResponse({ error: 'undo_window_expired' }, 409),
      );
    render(<TicketReport draftUrl="/api/chat/ticket-drafts/" />);

    fillForm();
    const publish = await screen.findByRole('button', { name: 'Veröffentlichen' });
    await waitFor(() => expect(publish).not.toBeDisabled());
    fireEvent.click(publish);
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'nicht veröffentlicht',
    );
    fireEvent.click(screen.getByRole('button', { name: 'Veröffentlichen' }));
    const number = await screen.findByText('#42');
    expect(number.closest('a')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Rückgängig machen' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'nicht mehr zurückgenommen',
    );
  });
});

describe('ChatWidget report entry', () => {
  const CONFIG = {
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

  it('shows "Problem melden" only with a draft URL and toggles the view', () => {
    const { unmount } = render(<ChatWidget config={CONFIG} />);
    fireEvent.click(screen.getByRole('button', { name: 'Hilfe-Chat öffnen' }));
    expect(screen.queryByRole('button', { name: 'Problem melden' })).toBeNull();
    unmount();

    render(
      <ChatWidget
        config={{ ...CONFIG, ticketDraftUrl: '/api/chat/ticket-drafts/' }}
      />,
    );
    fireEvent.click(screen.getByRole('button', { name: 'Hilfe-Chat öffnen' }));
    fireEvent.click(screen.getByRole('button', { name: 'Problem melden' }));
    expect(screen.getByLabelText('Titel')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Problem melden' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Zurück zum Chat' }));
    expect(screen.queryByLabelText('Titel')).toBeNull();
  });
});
