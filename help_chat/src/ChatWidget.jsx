import { useEffect, useRef, useState } from 'react';
import { getJson, postJson } from './api.js';
import { fillTemplate } from './config.js';
import { MarkdownBlock, MarkdownText } from './markdown.jsx';
import TicketWizard from './TicketWizard.jsx';

export const THINKING_PHRASES = [
  'Ball in Bewegung …',
  'Spielzug wird aufgebaut …',
  'Auf zum Touchdown …',
];

export const STORAGE_KEY = 'leaguesphere.chat.conversation-id';

const MAX_NETWORK_ERRORS = 2;
const PHRASE_INTERVAL_MS = 1800;
const MAX_MESSAGE_LENGTH = 4000;

const STARTERS = [
  'Wie erfasse ich Ergebnisse?',
  'Wie funktioniert die Tabelle?',
  'Wo finde ich Hilfe zu Spieltagen?',
];

function readStoredConversationId(storage = window.sessionStorage) {
  try {
    const raw = storage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const id = Number(raw);
    return Number.isInteger(id) && id > 0 ? id : null;
  } catch {
    return null;
  }
}

function rememberConversationId(id) {
  try {
    window.sessionStorage.setItem(STORAGE_KEY, String(id));
  } catch {
    // Private mode or a full storage quota: the conversation still works for
    // this page; only the reload resume is unavailable.
  }
}

function forgetConversationId() {
  try {
    window.sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // Nothing to do; server-side expiry still bounds the conversation.
  }
}

function isApprovedHref(url) {
  return typeof url === 'string' && url.startsWith('/') && !url.startsWith('//');
}

/**
 * Only URLs supplied by the app API are rendered. The model never authors a
 * link, and the widget still refuses absolute or protocol-relative targets.
 */
export function approvedLinks(data) {
  if (!data || typeof data !== 'object') return [];
  const links = [];
  const seen = new Set();
  const add = (url, label, icon) => {
    if (!isApprovedHref(url)) return;
    if (typeof label !== 'string' || !label.trim()) return;
    if (seen.has(url)) return;
    seen.add(url);
    links.push({ url, label: label.trim(), icon });
  };

  add(data.login_url, 'Anmelden und fortfahren', 'box-arrow-in-right');
  if (Array.isArray(data.suggestions)) {
    data.suggestions.forEach((suggestion) => {
      if (!suggestion || typeof suggestion !== 'object') return;
      add(suggestion.url, suggestion.title, 'journal-text');
    });
  }
  return links;
}

function turnsToMessages(turns) {
  if (!Array.isArray(turns)) return [];
  return turns
    .filter(
      (turn) =>
        turn &&
        (turn.role === 'user' || turn.role === 'assistant') &&
        typeof turn.text === 'string' &&
        turn.text.trim(),
    )
    .map((turn) => ({
      role: turn.role,
      text: turn.text,
      links: approvedLinks(turn),
    }));
}

function FootballSpinner() {
  return (
    <svg
      aria-hidden="true"
      className="ls-chat-ball"
      focusable="false"
      height="30"
      viewBox="0 0 40 26"
      width="38"
    >
      <ellipse
        cx="20"
        cy="13"
        fill="#8b4513"
        rx="17"
        ry="9"
        stroke="#5a2d0c"
        strokeWidth="1.5"
      />
      <path
        d="M7 13 Q20 4 33 13 M7 13 Q20 22 33 13"
        fill="none"
        stroke="#f8f9fa"
        strokeWidth="1.1"
      />
      <path
        d="M17 9.5 L23 16.5 M17 16.5 L23 9.5 M20 8 L20 18"
        stroke="#f8f9fa"
        strokeWidth="1.2"
      />
    </svg>
  );
}

function Message({ message }) {
  const isUser = message.role === 'user';
  return (
    <div
      className={[
        'ls-chat-message',
        isUser ? 'ls-chat-message--user' : 'ls-chat-message--assistant',
        message.error ? 'ls-chat-message--error' : '',
      ]
        .filter(Boolean)
        .join(' ')}
    >
      <div className="ls-chat-bubble">
        {!isUser && <span className="ls-chat-author">Copilot</span>}
        <p className="ls-chat-text">
          <MarkdownText text={message.text} />
        </p>
        {message.links && message.links.length > 0 && (
          <ul className="ls-chat-links">
            {message.links.map((link) => (
              <li key={link.url}>
                <a className="ls-chat-link" href={link.url}>
                  <i
                    aria-hidden="true"
                    className={`bi bi-${link.icon || 'journal-text'} me-1`}
                  />
                  {link.label}
                </a>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

function EmptyState({ onPick }) {
  return (
    <div className="ls-chat-empty">
      <div aria-hidden="true" className="ls-chat-empty-icon">
        ⚽
      </div>
      <p className="ls-chat-empty-title">Frag mich rund um LeagueSphere.</p>
      <p className="ls-chat-empty-copy">
        Spieltage, Tabellen, Ergebnisse oder eine Funktion, die nicht so will
        wie gedacht.
      </p>
      <div className="ls-chat-starters">
        {STARTERS.map((starter) => (
          <button
            className="ls-chat-starter"
            key={starter}
            onClick={() => onPick(starter)}
            type="button"
          >
            {starter}
          </button>
        ))}
      </div>
    </div>
  );
}

export default function ChatWidget({ config }) {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState([]);
  const [conversationId, setConversationId] = useState(null);
  const [question, setQuestion] = useState('');
  const [pending, setPending] = useState(false);
  const [phraseIndex, setPhraseIndex] = useState(0);
  const [status, setStatus] = useState('');
  const [draft, setDraft] = useState(null);
  const [ticketBusy, setTicketBusy] = useState(false);
  const [wizardOpen, setWizardOpen] = useState(false);
  const [ticketError, setTicketError] = useState('');

  const canReport =
    Boolean(config.ticketEnabled) &&
    Boolean(config.authenticated) &&
    Boolean(config.ticketDraftUrl);

  const launcherRef = useRef(null);
  const inputRef = useRef(null);
  const messagesRef = useRef(null);
  const messagesStateRef = useRef(messages);
  const submittingRef = useRef(false);
  const generationRef = useRef(0);
  const pollTimerRef = useRef(null);
  const pollTokenRef = useRef(0);
  const nextMessageIdRef = useRef(1);

  useEffect(() => {
    messagesStateRef.current = messages;
  }, [messages]);

  useEffect(() => {
    if (!open) return;
    inputRef.current?.focus();
  }, [open]);

  useEffect(() => {
    if (!open) return undefined;
    const onKeyDown = (event) => {
      if (event.key !== 'Escape') return;
      event.stopPropagation();
      setOpen(false);
      launcherRef.current?.focus();
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [open]);

  useEffect(() => {
    if (!pending) return undefined;
    const timer = window.setInterval(
      () => setPhraseIndex((current) => (current + 1) % THINKING_PHRASES.length),
      PHRASE_INTERVAL_MS,
    );
    return () => window.clearInterval(timer);
  }, [pending]);

  useEffect(() => {
    const container = messagesRef.current;
    if (container) container.scrollTop = container.scrollHeight;
  }, [messages, pending]);

  useEffect(() => {
    return () => {
      pollTokenRef.current += 1;
      if (pollTimerRef.current !== null) {
        window.clearTimeout(pollTimerRef.current);
        pollTimerRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    const stored = readStoredConversationId();
    if (!stored) return undefined;
    const generation = generationRef.current;
    let cancelled = false;

    getJson(fillTemplate(config.conversationUrlTemplate, stored))
      .then((data) => {
        if (cancelled || generation !== generationRef.current) return;
        if (data.state !== 'active') {
          forgetConversationId();
          return;
        }
        if (messagesStateRef.current.length > 0) return;
        setConversationId(stored);
        setMessages(turnsToMessages(data.turns));
        const pendingJob = data.pending_job;
        if (
          pendingJob &&
          Number.isInteger(pendingJob.job_id) &&
          pendingJob.job_id > 0 &&
          (pendingJob.state === 'queued' || pendingJob.state === 'running')
        ) {
          setPending(true);
          setPhraseIndex(0);
          setStatus('Antwort wird vorbereitet.');
          startPolling(pendingJob.job_id, generation);
        }
      })
      .catch(() => {
        if (cancelled || generation !== generationRef.current) return;
        forgetConversationId();
      });

    return () => {
      cancelled = true;
    };
    // startPolling is recreated per render by design; this restore must run
    // once per stored conversation, not restart on unrelated renders.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [config.conversationUrlTemplate]);

  function stopPolling() {
    pollTokenRef.current += 1;
    if (pollTimerRef.current !== null) {
      window.clearTimeout(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }

  function addMessage(message) {
    const entry = {
      ...message,
      key: nextMessageIdRef.current,
    };
    nextMessageIdRef.current += 1;
    setMessages((current) => [...current, entry]);
  }

  function addAssistant(data) {
    const reply =
      typeof data.reply === 'string' && data.reply.trim()
        ? data.reply.trim()
        : 'Keine Antwort verfügbar.';
    addMessage({
      role: 'assistant',
      text: reply,
      links: approvedLinks(data),
    });
  }

  function addError(text) {
    addMessage({ role: 'assistant', text, error: true, links: [] });
  }

  async function submitTicket(payload) {
    setTicketBusy(true);
    setTicketError('');
    setStatus('Ticket-Entwurf wird erstellt.');
    try {
      const draftData = await postJson(config.ticketDraftUrl, {
        ...payload,
        ...(conversationId ? { conversation_id: conversationId } : {}),
      });
      setDraft(draftData);
      setWizardOpen(false);
      try {
        const created = await postJson(
          fillTemplate(config.ticketConfirmTemplate, draftData.draft_id),
          { payload_hash: draftData.payload_hash, confirm: true },
        );
        setDraft(created);
        addAssistant({
          reply: `Ticket #${created.issue_number} wurde erstellt.`,
        });
        setStatus('Ticket erstellt.');
      } catch {
        addError(
          'Der Ticket-Entwurf ist bereit, konnte aber nicht erstellt werden. Bitte versuche es erneut.',
        );
        setStatus('Ticket fehlgeschlagen.');
      }
    } catch {
      setTicketError(
        'Der Ticket-Entwurf konnte nicht erstellt werden. Bitte versuche es erneut.',
      );
      setStatus('Ticket-Entwurf fehlgeschlagen.');
    } finally {
      setTicketBusy(false);
    }
  }

  async function confirmTicket() {
    setTicketBusy(true);
    setStatus('Ticket wird erstellt.');
    try {
      const data = await postJson(
        fillTemplate(config.ticketConfirmTemplate, draft.draft_id),
        { payload_hash: draft.payload_hash, confirm: true },
      );
      setDraft(data);
      addAssistant({ reply: `Ticket #${data.issue_number} wurde erstellt.` });
      setStatus('Ticket erstellt.');
    } catch {
      addError('Das Ticket konnte nicht erstellt werden.');
      setStatus('Ticket fehlgeschlagen.');
    } finally {
      setTicketBusy(false);
    }
  }

  async function undoTicket() {
    setTicketBusy(true);
    setStatus('Ticket wird geschlossen.');
    try {
      const data = await postJson(
        fillTemplate(config.ticketUndoTemplate, draft.draft_id),
        {},
      );
      setDraft({ ...draft, state: data.state });
      addAssistant({ reply: 'Ticket wurde wieder geschlossen.' });
      setStatus('Ticket geschlossen.');
    } catch {
      addError('Das Ticket konnte nicht geschlossen werden.');
      setStatus('Ticket schließen fehlgeschlagen.');
    } finally {
      setTicketBusy(false);
    }
  }

  function dismissDraft() {
    setDraft(null);
    setStatus('Ticket-Entwurf verworfen.');
  }

  function failChat(text, generation) {
    if (generation !== generationRef.current) return;
    stopPolling();
    setPending(false);
    setStatus('Antwort fehlgeschlagen.');
    addError(text);
  }

  function finishJob(data, generation) {
    if (generation !== generationRef.current) return;
    stopPolling();
    setPending(false);
    if (data.stage === 'done') {
      addAssistant(data);
      setStatus('Antwort erhalten.');
      return;
    }
    setStatus('Antwort fehlgeschlagen.');
    addError(
      'Die Antwort konnte nicht erstellt werden. Bitte versuche es erneut.',
    );
  }

  function startPolling(jobId, generation) {
    stopPolling();
    const token = pollTokenRef.current;
    const maxAttempts = config.pollMaxAttempts;
    const baseDelay = config.pollBaseDelayMs;
    const maxDelay = config.pollMaxDelayMs;
    let attempt = 0;
    let networkErrors = 0;

    const schedule = () => {
      attempt += 1;
      if (attempt >= maxAttempts) {
        failChat(
          'Die Antwort dauert zu lange. Bitte versuche es später erneut.',
          generation,
        );
        return;
      }
      const delay = Math.min(baseDelay * 2 ** (attempt - 1), maxDelay);
      pollTimerRef.current = window.setTimeout(tick, delay);
    };

    const tick = async () => {
      if (token !== pollTokenRef.current || generation !== generationRef.current) {
        return;
      }
      let data;
      try {
        data = await getJson(fillTemplate(config.jobUrlTemplate, jobId));
      } catch (error) {
        if (
          token !== pollTokenRef.current ||
          generation !== generationRef.current
        ) {
          return;
        }
        const transient = !error.status || error.status >= 500;
        if (transient && networkErrors < MAX_NETWORK_ERRORS) {
          networkErrors += 1;
          schedule();
          return;
        }
        failChat(
          'Der Chat ist gerade nicht erreichbar. Bitte versuche es später erneut.',
          generation,
        );
        return;
      }
      if (token !== pollTokenRef.current || generation !== generationRef.current) {
        return;
      }
      if (data.stage === 'done') {
        finishJob(data, generation);
        return;
      }
      if (data.stage === 'failed' || data.stage === 'cancelled') {
        finishJob(data, generation);
        return;
      }
      schedule();
    };

    tick();
  }

  async function createConversation() {
    const data = await postJson(config.conversationsUrl, {});
    const id = Number(data.conversation_id);
    if (!Number.isInteger(id) || id <= 0) {
      throw new Error('invalid_conversation');
    }
    setConversationId(id);
    rememberConversationId(id);
    return id;
  }

  async function send(event) {
    event.preventDefault();
    const message = question.trim();
    if (!message || pending || submittingRef.current) return;

    submittingRef.current = true;
    const generation = generationRef.current;
    setQuestion('');
    setPending(true);
    setPhraseIndex(0);
    setStatus('Nachricht gesendet. Antwort wird vorbereitet.');
    addMessage({ role: 'user', text: message, links: [] });

    try {
      let id = conversationId;
      if (id === null) {
        id = await createConversation();
        if (generation !== generationRef.current) return;
      }

      let data;
      try {
        data = await postJson(
          fillTemplate(config.messageUrlTemplate, id),
          { message },
        );
      } catch (error) {
        if (generation !== generationRef.current) return;
        if (error.status !== 404 && error.status !== 409) throw error;
        // The stored conversation expired or was closed elsewhere: start a
        // fresh one and resend once instead of failing the user's question.
        forgetConversationId();
        setConversationId(null);
        id = await createConversation();
        if (generation !== generationRef.current) return;
        data = await postJson(fillTemplate(config.messageUrlTemplate, id), {
          message,
        });
      }

      if (generation !== generationRef.current) return;
      if (
        data.stage === 'done' ||
        data.stage === 'failed' ||
        data.stage === 'cancelled'
      ) {
        finishJob(data, generation);
        return;
      }
      if (!data.job_id) throw new Error('missing_job');
      startPolling(data.job_id, generation);
    } catch {
      if (generation !== generationRef.current) return;
      failChat(
        'Der Chat ist gerade nicht erreichbar. Bitte versuche es später erneut.',
        generation,
      );
    } finally {
      submittingRef.current = false;
    }
  }

  async function startNewConversation() {
    const previousId = conversationId;
    generationRef.current += 1;
    stopPolling();
    submittingRef.current = false;
    setPending(false);
    setDraft(null);
    setTicketBusy(false);
    setWizardOpen(false);
    setTicketError('');
    setPhraseIndex(0);
    setConversationId(null);
    forgetConversationId();
    setMessages([]);
    setQuestion('');
    setStatus('Neue Unterhaltung gestartet.');
    inputRef.current?.focus();

    if (previousId === null) return;
    try {
      await postJson(fillTemplate(config.closeUrlTemplate, previousId), {});
    } catch {
      // The local reset is enough: the stale conversation expires server-side.
    }
  }

  function closePanel() {
    setOpen(false);
    launcherRef.current?.focus();
  }

  function onComposerKeyDown(event) {
    if (event.key !== 'Enter' || event.shiftKey) return;
    event.preventDefault();
    send(event);
  }

  function pickStarter(starter) {
    setQuestion(starter);
    inputRef.current?.focus();
  }

  const visibleMessages = messages.map((message, index) => (
    <Message key={message.key ?? `history-${index}`} message={message} />
  ));

  return (
    <>
      <button
        aria-controls={open ? 'ls-chat-panel' : undefined}
        aria-expanded={open}
        aria-label={open ? 'Hilfe-Chat schließen' : 'Hilfe-Chat öffnen'}
        className="ls-chat-launcher"
        onClick={open ? closePanel : () => setOpen(true)}
        ref={launcherRef}
        type="button"
      >
        <i aria-hidden="true" className="bi bi-chat-dots-fill" />
        <span>Hilfe</span>
      </button>

      {open && (
        <section
          aria-labelledby="ls-chat-title"
          className="ls-chat-panel"
          id="ls-chat-panel"
          role="dialog"
        >
          <header className="ls-chat-header">
            <div className="ls-chat-heading">
              <span aria-hidden="true" className="ls-chat-logo">
                <i className="bi bi-chat-heart-fill" />
              </span>
              <div>
                <h2 className="ls-chat-title" id="ls-chat-title">
                  Hilfe-Chat
                </h2>
                <p className="ls-chat-subtitle">Fragen zu LeagueSphere</p>
              </div>
            </div>
            <div className="ls-chat-header-actions">
              <button
                className="ls-chat-new"
                onClick={startNewConversation}
                type="button"
              >
                Neue Unterhaltung
              </button>
              <button
                aria-label="Chat schließen"
                className="ls-chat-close"
                onClick={closePanel}
                type="button"
              >
                <i aria-hidden="true" className="bi bi-x-lg" />
              </button>
            </div>
          </header>

          {wizardOpen ? (
            <TicketWizard
              busy={ticketBusy}
              currentPath={window.location.pathname}
              currentUrl={window.location.href}
              error={ticketError}
              onCancel={() => {
                setWizardOpen(false);
                setTicketError('');
              }}
              onSubmit={submitTicket}
            />
          ) : (
            <>
              <div
                aria-label="Unterhaltung"
                aria-live="polite"
                aria-relevant="additions"
                className="ls-chat-body"
                ref={messagesRef}
                role="log"
              >
            {messages.length === 0 && !pending && (
              <EmptyState onPick={pickStarter} />
            )}
            {visibleMessages}
            {pending && (
              <div className="ls-chat-thinking">
                <FootballSpinner />
                <span className="ls-chat-thinking-text">
                  {THINKING_PHRASES[phraseIndex]}
                </span>
              </div>
            )}
          </div>

          <p aria-live="polite" className="ls-chat-sr-only" role="status">
            {status}
          </p>

          <form className="ls-chat-composer" onSubmit={send}>
            <label className="visually-hidden" htmlFor="ls-chat-input">
              Deine Frage
            </label>
            <textarea
              className="ls-chat-input"
              id="ls-chat-input"
              maxLength={MAX_MESSAGE_LENGTH}
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={onComposerKeyDown}
              placeholder="Frag mich z. B. nach Ergebnissen …"
              ref={inputRef}
              rows={2}
              value={question}
            />
            <div className="ls-chat-composer-actions">
              <span className="ls-chat-hint">
                Enter sendet · Shift+Enter für eine neue Zeile
              </span>
              <button
                className="btn btn-primary ls-chat-send"
                disabled={pending || !question.trim()}
                type="submit"
              >
                {pending ? 'Wartet …' : 'Senden'}
                <i aria-hidden="true" className="bi bi-send-fill ms-1" />
              </button>
            </div>
          </form>

          {canReport && !draft && (
            <button
              className="btn btn-outline-secondary ls-chat-report"
              disabled={ticketBusy}
              onClick={() => {
                setTicketError('');
                setWizardOpen(true);
              }}
              type="button"
            >
              <i aria-hidden="true" className="bi bi-flag me-1" />
              Problem melden
            </button>
          )}

          {draft && (
            <section aria-label="Ticket-Entwurf" className="ls-chat-draft">
              <p className="ls-chat-draft-label">Ticket-Entwurf</p>
              <p className="ls-chat-draft-title">{draft.title}</p>
              <p className="ls-chat-draft-body">
                <MarkdownBlock text={draft.body} />
              </p>
              {draft.warnings.length > 0 && (
                <ul className="ls-chat-draft-warnings">
                  {draft.warnings.map((warning) => (
                    <li key={warning}>{warning}</li>
                  ))}
                </ul>
              )}
              {draft.issue_number ? (
                <div className="ls-chat-draft-actions">
                  <p className="ls-chat-draft-issue">
                    {draft.state === 'undone'
                      ? 'Ticket wurde wieder geschlossen.'
                      : `Ticket #${draft.issue_number} wurde erstellt.`}
                  </p>
                  <a
                    className="ls-chat-link"
                    href={draft.issue_url}
                    rel="noopener noreferrer"
                    target="_blank"
                  >
                    <i
                      aria-hidden="true"
                      className="bi bi-box-arrow-up-right me-1"
                    />
                    Ticket öffnen
                  </a>
                  {draft.state === 'committed' && (
                    <button
                      className="btn btn-outline-danger btn-sm"
                      disabled={ticketBusy}
                      onClick={undoTicket}
                      type="button"
                    >
                      Rückgängig
                    </button>
                  )}
                </div>
              ) : (
                <div className="ls-chat-draft-actions">
                  <button
                    className="btn btn-primary btn-sm"
                    disabled={ticketBusy}
                    onClick={confirmTicket}
                    type="button"
                  >
                    Ticket erstellen
                  </button>
                  <button
                    className="btn btn-outline-secondary btn-sm"
                    disabled={ticketBusy}
                    onClick={dismissDraft}
                    type="button"
                  >
                    Verwerfen
                  </button>
                </div>
              )}
            </section>
          )}
            </>
          )}
        </section>
      )}
    </>
  );
}
