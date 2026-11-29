import { useState } from 'react';
import { getJson, postJson } from './api.js';

export const ERROR_MESSAGES = {
  chat_unavailable: 'Chat derzeit nicht verfügbar.',
  rate_limited: 'Zu viele Anfragen. Bitte später erneut versuchen.',
  invalid_message: 'Bitte gib eine Frage ein.',
  message_too_long: 'Die Frage ist zu lang.',
  authentication_required: 'Bitte melde dich an.',
  ticket_unavailable: 'Tickets sind derzeit nicht verfügbar.',
};

function isPending(data) {
  return Boolean(data.stage) && data.stage !== 'done' && data.stage !== 'failed';
}

export default function ChatWidget({ config }) {
  const [question, setQuestion] = useState('');
  const [status, setStatus] = useState('');
  const [links, setLinks] = useState([]);
  const [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState(false);
  const canReport = config.authenticated === '1' && Boolean(config.ticketDraftUrl);

  function renderResult(data) {
    setStatus(data.reply || '');
    const next = [];
    if (data.login_url) next.push({ url: data.login_url, label: 'Anmelden und fortfahren' });
    (data.suggestions || []).forEach((topic) => {
      next.push({ url: topic.url, label: topic.title });
    });
    setLinks(next);
  }

  async function pollJob(jobId, attempts) {
    if (attempts === 0) {
      setStatus('Antwort nicht verfügbar.');
      return;
    }
    try {
      const data = await getJson(config.pollUrlTemplate.replace('0', String(jobId)));
      if (isPending(data)) {
        window.setTimeout(() => pollJob(jobId, attempts - 1), 2000);
      } else {
        renderResult(data);
      }
    } catch {
      setStatus('Chat nicht verfügbar.');
    }
  }

  async function send(event) {
    event.preventDefault();
    const message = question.trim();
    if (!message || busy) return;
    setBusy(true);
    setDraft(null);
    setStatus('Suche …');
    setLinks([]);
    try {
      const data = await postJson(config.chatUrl, { message });
      if (isPending(data)) {
        setStatus('Frage wird bearbeitet …');
        pollJob(data.job_id, 30);
      } else {
        renderResult(data);
      }
    } catch (error) {
      setStatus(ERROR_MESSAGES[error.message] || 'Chat nicht verfügbar.');
    } finally {
      setBusy(false);
    }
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
      setStatus(data.warning);
      setLinks([]);
    } catch (error) {
      setStatus(ERROR_MESSAGES[error.message] || 'Ticket nicht verfügbar.');
    }
  }

  async function confirmTicket() {
    if (!draft || !config.ticketConfirmTemplate) return;
    try {
      const data = await postJson(
        config.ticketConfirmTemplate.replace('0', String(draft.draft_id)),
        {},
      );
      setStatus(`Ticket ${data.issue_number} wurde erstellt.`);
      setDraft({ ...draft, committed: true });
    } catch (error) {
      setStatus(ERROR_MESSAGES[error.message] || 'Ticket nicht verfügbar.');
    }
  }

  async function undoTicket() {
    if (!draft || !config.ticketUndoTemplate) return;
    try {
      const data = await postJson(
        config.ticketUndoTemplate.replace('0', String(draft.draft_id)),
        {},
      );
      setStatus('Ticket wurde wieder geschlossen.');
      setDraft({ ...draft, undone: data.state === 'undone' });
    } catch (error) {
      setStatus(ERROR_MESSAGES[error.message] || 'Ticket nicht verfügbar.');
    }
  }

  return (
    <section className="card mb-4 border-primary" id="help-chat" aria-label="Frage zur Hilfe">
      <div className="card-header fw-bold">Frage zur Hilfe</div>
      <div className="card-body">
        <form className="d-flex gap-2" onSubmit={send}>
          <input
            className="form-control"
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            placeholder="z. B. Wie erfasse ich Ergebnisse?"
            aria-label="Deine Frage"
            maxLength={4000}
          />
          <button className="btn btn-primary text-nowrap" type="submit" disabled={busy}>
            Fragen
          </button>
        </form>
        <p className="small text-muted mt-2 mb-0" role="status">{status}</p>
        <ul className="mt-2 mb-0">
          {links.map((link) => (
            <li key={link.url}><a href={link.url}>{link.label}</a></li>
          ))}
        </ul>
        {canReport && !draft && (
          <button className="btn btn-outline-secondary btn-sm mt-3" type="button" onClick={reportProblem}>
            Problem melden
          </button>
        )}
        {draft && (
          <div className="border rounded p-3 mt-3">
            <strong>{draft.title}</strong>
            <p className="small mb-2">{draft.body}</p>
            {!draft.committed && (
              <button className="btn btn-primary btn-sm me-2" type="button" onClick={confirmTicket}>
                Bestätigen
              </button>
            )}
            {draft.committed && !draft.undone && (
              <button className="btn btn-outline-danger btn-sm" type="button" onClick={undoTicket}>
                Rückgängig
              </button>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
