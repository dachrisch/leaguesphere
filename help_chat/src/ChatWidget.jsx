import { useEffect, useState } from 'react';
import { getJson, postJson } from './api.js';

const STORAGE_KEY = 'leaguesphere-chat-conversation';
const THINKING_PHRASES = [
  'Ball in Bewegung …',
  'Spielzug wird aufgebaut …',
  'Auf zum Touchdown …',
];

function linksFrom(data) {
  const links = [];
  if (data.login_url) {
    links.push({ url: data.login_url, label: 'Anmelden und fortfahren' });
  }
  (data.suggestions || []).forEach((topic) => {
    links.push({ url: topic.url, label: topic.title });
  });
  return links;
}

export default function ChatWidget({ config }) {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState([]);
  const [question, setQuestion] = useState('');
  const [conversationId, setConversationId] = useState(null);
  const [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState(false);
  const [phraseIndex, setPhraseIndex] = useState(0);
  const canReport = config.authenticated === '1' && Boolean(config.ticketDraftUrl);

  useEffect(() => {
    if (!pending) return undefined;
    const timer = window.setInterval(
      () => setPhraseIndex((current) => (current + 1) % THINKING_PHRASES.length),
      1800,
    );
    return () => window.clearInterval(timer);
  }, [pending]);

  useEffect(() => {
    try {
      const stored = JSON.parse(window.sessionStorage.getItem(STORAGE_KEY) || 'null');
      if (!stored || (config.contextKey && stored.context !== config.contextKey)) return;
      getJson(config.conversationUrlTemplate.replace('0', String(stored.id)))
        .then((data) => {
          if (data.state === 'active') {
            setConversationId(stored.id);
            setMessages(
              (data.turns || []).map((turn) => ({
                ...turn,
                links: linksFrom(turn),
              })),
            );
          } else {
            window.sessionStorage.removeItem(STORAGE_KEY);
          }
        })
        .catch(() => window.sessionStorage.removeItem(STORAGE_KEY));
    } catch {
      window.sessionStorage.removeItem(STORAGE_KEY);
    }
  }, [config.contextKey, config.conversationUrlTemplate]);

  function remember(id) {
    window.sessionStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({ id, context: config.contextKey || '' }),
    );
  }

  function clearConversation() {
    window.sessionStorage.removeItem(STORAGE_KEY);
    setConversationId(null);
    setMessages([]);
    setDraft(null);
  }

  function appendAssistant(text, data = {}) {
    setMessages((current) => [
      ...current,
      { role: 'assistant', text, links: linksFrom(data) },
    ]);
  }

  function pollJob(jobId, attempts) {
    if (attempts <= 0) {
      appendAssistant('Antwort nicht verfügbar.');
      setPending(false);
      return;
    }
    getJson(config.pollUrlTemplate.replace('0', String(jobId)))
      .then((data) => {
        if (data.stage === 'done' || data.stage === 'failed') {
          appendAssistant(data.reply || 'Keine Antwort verfügbar.', data);
          setPending(false);
        } else if (!data.stage) {
          appendAssistant('Chat nicht verfügbar.');
          setPending(false);
        } else {
          window.setTimeout(() => pollJob(jobId, attempts - 1), 2000);
        }
      })
      .catch(() => {
        appendAssistant('Chat nicht verfügbar.');
        setPending(false);
      });
  }

  async function send(event) {
    event.preventDefault();
    const message = question.trim();
    if (!message || busy) return;
    setBusy(true);
    setQuestion('');
    setDraft(null);
    setPhraseIndex(0);
    setPending(true);
    setMessages((current) => [...current, { role: 'user', text: message }]);
    try {
      const payload = { message, context: config.contextKey || '' };
      if (conversationId) payload.conversation_id = conversationId;
      const data = await postJson(config.chatUrl, payload);
      setConversationId(data.conversation_id);
      remember(data.conversation_id);
      if (data.stage === 'done' || data.stage === 'failed') {
        appendAssistant(data.reply || 'Keine Antwort verfügbar.', data);
        setPending(false);
      } else {
        pollJob(data.job_id, 60);
      }
    } catch {
      appendAssistant('Chat nicht verfügbar.');
      setPending(false);
    } finally {
      setBusy(false);
    }
  }

  async function newConversation() {
    if (conversationId) {
      try {
        await postJson(
          config.conversationCloseTemplate.replace('0', String(conversationId)),
          {},
        );
      } catch {
        // Closing locally is enough; a stale session expires server-side.
      }
    }
    clearConversation();
  }

  async function reportProblem() {
    const message = question.trim();
    if (!message || !config.ticketDraftUrl) return;
    try {
      const data = await postJson(config.ticketDraftUrl, {
        category: 'bug',
        title: message.slice(0, 200),
        body: message,
      });
      setDraft(data);
      appendAssistant(data.warning);
    } catch {
      appendAssistant('Ticket nicht verfügbar.');
    }
  }

  async function confirmTicket() {
    if (!draft || !config.ticketConfirmTemplate) return;
    try {
      const data = await postJson(
        config.ticketConfirmTemplate.replace('0', String(draft.draft_id)),
        {},
      );
      appendAssistant(`Ticket ${data.issue_number} wurde erstellt.`);
      setDraft({ ...draft, committed: true });
    } catch {
      appendAssistant('Ticket nicht verfügbar.');
    }
  }

  async function undoTicket() {
    if (!draft || !config.ticketUndoTemplate) return;
    try {
      await postJson(
        config.ticketUndoTemplate.replace('0', String(draft.draft_id)),
        {},
      );
      appendAssistant('Ticket wurde wieder geschlossen.');
      setDraft({ ...draft, undone: true });
    } catch {
      appendAssistant('Ticket nicht verfügbar.');
    }
  }

  return (
    <>
      <button
        type="button"
        className="btn btn-primary ls-chat-launcher"
        aria-label="Hilfe-Chat öffnen"
        onClick={() => setOpen(!open)}
      >
        <i className="bi bi-chat-dots" aria-hidden="true" /> Hilfe
      </button>
      {open && (
        <section className="card ls-chat-drawer" aria-label="Frage zur Hilfe">
          <div className="card-header d-flex justify-content-between align-items-center">
            <strong>Frage zur Hilfe</strong>
            <button
              type="button"
              className="btn btn-sm btn-outline-secondary"
              onClick={newConversation}
            >
              Neue Unterhaltung
            </button>
          </div>
          <div className="card-body">
            <div className="ls-chat-messages" aria-live="polite">
              {messages.map((turn, index) => (
                <div
                  key={index}
                  className={turn.role === 'user' ? 'ls-chat-user' : 'ls-chat-assistant'}
                >
                  <strong>{turn.role === 'user' ? 'Du' : 'Hilfe'}: </strong>
                  {turn.text}
                  {(turn.links || []).map((link) => (
                    <div key={link.url}>
                      <a href={link.url}>{link.label}</a>
                    </div>
                  ))}
                </div>
              ))}
            </div>
            {pending && (
              <div className="ls-chat-thinking" role="status" aria-live="polite">
                <svg
                  className="ls-chat-ball"
                  viewBox="0 0 40 24"
                  width="34"
                  height="20"
                  aria-hidden="true"
                >
                  <ellipse
                    cx="20"
                    cy="12"
                    rx="16"
                    ry="8"
                    fill="#8b4513"
                    stroke="#5a2d0c"
                    strokeWidth="1.5"
                  />
                  <path
                    d="M8 12 Q20 4 32 12 M8 12 Q20 20 32 12"
                    fill="none"
                    stroke="#f8f9fa"
                    strokeWidth="1"
                  />
                  <path
                    d="M17 9 L23 15 M17 15 L23 9 M20 8 L20 16"
                    stroke="#f8f9fa"
                    strokeWidth="1.2"
                  />
                </svg>
                <span>{THINKING_PHRASES[phraseIndex]}</span>
              </div>
            )}
            <form className="d-flex gap-2 mt-3" onSubmit={send}>
              <input
                className="form-control"
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
                placeholder="Deine Frage"
                aria-label="Deine Frage"
                maxLength={4000}
              />
              <button className="btn btn-primary" type="submit" disabled={busy}>
                Fragen
              </button>
            </form>
            {canReport && !draft && (
              <button
                className="btn btn-outline-secondary btn-sm mt-3"
                type="button"
                onClick={reportProblem}
              >
                Problem melden
              </button>
            )}
            {draft && (
              <div className="border rounded p-3 mt-3">
                <strong>{draft.title}</strong>
                <p className="small mb-2">{draft.body}</p>
                {!draft.committed && (
                  <button
                    className="btn btn-primary btn-sm me-2"
                    type="button"
                    onClick={confirmTicket}
                  >
                    Bestätigen
                  </button>
                )}
                {draft.committed && !draft.undone && (
                  <button
                    className="btn btn-outline-danger btn-sm"
                    type="button"
                    onClick={undoTicket}
                  >
                    Rückgängig
                  </button>
                )}
              </div>
            )}
          </div>
        </section>
      )}
    </>
  );
}
