import { useEffect, useState } from 'react';
import { getJson, postJson } from './api.js';

const ISSUE_URL = /^https:\/\/github\.com\/[\w.-]+\/[\w.-]+\/issues\/\d+$/;
const MAX_TITLE_LENGTH = 200;
const MAX_BODY_LENGTH = 4000;

const ERRORS = {
  authentication_required: 'Bitte melde dich an, um ein Problem zu melden.',
  ticket_unavailable: 'Problemmeldungen sind gerade nicht verfügbar.',
  rate_limited: 'Du hast heute schon genug Meldungen erstellt.',
  reconcile_pending:
    'Die letzte Veröffentlichung ist noch ungeklärt. Bestätige den Entwurf erneut.',
  undo_window_expired: 'Die Meldung kann nicht mehr zurückgenommen werden.',
};

/** Only links to an issue of a GitHub repository are rendered. */
export function isIssueUrl(url) {
  return typeof url === 'string' && ISSUE_URL.test(url);
}

function errorText(error, fallback) {
  return ERRORS[error && error.code] || fallback;
}

function IssueLink({ url, children }) {
  if (!isIssueUrl(url)) return <span>{children}</span>;
  return (
    <a href={url} rel="noopener noreferrer" target="_blank">
      {children}
    </a>
  );
}

/**
 * „Problem melden“: draft → duplicate check → confirm → optional undo.
 *
 * Every step is an explicit click; nothing is published before the user has
 * seen the final text (after redaction) and the possible duplicates.
 */
export default function TicketReport({ draftUrl, conversationId, onClose }) {
  const [category, setCategory] = useState('bug');
  const [title, setTitle] = useState('');
  const [body, setBody] = useState('');
  const [draft, setDraft] = useState(null);
  // Kept across „Bearbeiten“, so an edit updates the draft instead of adding one.
  const [draftId, setDraftId] = useState(null);
  const [duplicates, setDuplicates] = useState(null);
  const [issue, setIssue] = useState(null);
  const [undone, setUndone] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!draft || !draft.duplicates_url) return undefined;
    let cancelled = false;
    getJson(draft.duplicates_url)
      .then((data) => {
        if (!cancelled) setDuplicates({ matches: data.matches || [] });
      })
      .catch(() => {
        if (!cancelled) {
          setDuplicates({
            matches: [],
            warning:
              'Die Suche nach ähnlichen Meldungen ist gerade nicht möglich.',
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [draft]);

  async function run(step, fallback) {
    setBusy(true);
    setError('');
    try {
      await step();
    } catch (failure) {
      setError(errorText(failure, fallback));
    } finally {
      setBusy(false);
    }
  }

  function createDraft(event) {
    event.preventDefault();
    const payload = { category, title: title.trim(), body: body.trim() };
    if (draftId) payload.draft_id = draftId;
    if (conversationId) payload.conversation_id = conversationId;
    run(async () => {
      const data = await postJson(draftUrl, payload);
      setDuplicates(null);
      setDraftId(data.draft_id);
      setDraft(data);
    }, 'Der Entwurf konnte nicht erstellt werden.');
  }

  function confirm() {
    run(async () => {
      const data = await postJson(draft.confirm_url, {
        payload_hash: draft.payload_hash,
        confirm: true,
      });
      setIssue(data);
    }, 'Die Meldung konnte nicht veröffentlicht werden. Versuche es erneut.');
  }

  function undo() {
    run(async () => {
      await postJson(draft.undo_url, {});
      setUndone(true);
    }, 'Die Meldung konnte nicht zurückgenommen werden.');
  }

  let content;
  if (undone) {
    content = <p>Die Meldung wurde geschlossen.</p>;
  } else if (issue) {
    content = (
      <>
        <p>
          Danke! Deine Meldung ist veröffentlicht:{' '}
          <IssueLink url={issue.issue_url}>#{issue.issue_number}</IssueLink>
        </p>
        <button
          className="btn btn-outline-secondary btn-sm"
          disabled={busy}
          onClick={undo}
          type="button"
        >
          Rückgängig machen
        </button>
      </>
    );
  } else if (draft) {
    content = (
      <>
        <p className="ls-chat-ticket-note">
          So wird deine Meldung öffentlich auf GitHub erscheinen:
        </p>
        <div className="ls-chat-ticket-preview">
          <strong>{draft.title}</strong>
          <p>{draft.body}</p>
        </div>
        {(draft.warnings || []).map((warning) => (
          <p className="ls-chat-ticket-warning" key={warning}>
            {warning}
          </p>
        ))}
        {duplicates === null && <p>Suche nach ähnlichen Meldungen …</p>}
        {duplicates && duplicates.warning && (
          <p className="ls-chat-ticket-warning">{duplicates.warning}</p>
        )}
        {duplicates && duplicates.matches.length > 0 && (
          <>
            <p>Gibt es das schon? Ähnliche Meldungen:</p>
            <ul className="ls-chat-links">
              {duplicates.matches.map((match) => (
                <li key={match.number}>
                  <IssueLink url={match.url}>
                    #{match.number} {match.title}
                  </IssueLink>
                </li>
              ))}
            </ul>
          </>
        )}
        <div className="ls-chat-ticket-actions">
          <button
            className="btn btn-outline-secondary btn-sm"
            disabled={busy}
            onClick={() => setDraft(null)}
            type="button"
          >
            Bearbeiten
          </button>
          <button
            className="btn btn-primary btn-sm"
            disabled={busy || duplicates === null}
            onClick={confirm}
            type="button"
          >
            Veröffentlichen
          </button>
        </div>
      </>
    );
  } else {
    content = (
      <form className="ls-chat-ticket-form" onSubmit={createDraft}>
        <label htmlFor="ls-chat-ticket-category">Art</label>
        <select
          id="ls-chat-ticket-category"
          onChange={(event) => setCategory(event.target.value)}
          value={category}
        >
          <option value="bug">Fehler</option>
          <option value="feature">Wunsch</option>
        </select>
        <label htmlFor="ls-chat-ticket-title">Titel</label>
        <input
          id="ls-chat-ticket-title"
          maxLength={MAX_TITLE_LENGTH}
          onChange={(event) => setTitle(event.target.value)}
          value={title}
        />
        <label htmlFor="ls-chat-ticket-body">Was ist passiert?</label>
        <textarea
          id="ls-chat-ticket-body"
          maxLength={MAX_BODY_LENGTH}
          onChange={(event) => setBody(event.target.value)}
          rows={5}
          value={body}
        />
        <p className="ls-chat-ticket-note">
          Die Meldung wird öffentlich auf GitHub sichtbar. Gib keine
          persönlichen Daten ein.
        </p>
        <button
          className="btn btn-primary btn-sm"
          disabled={busy || !title.trim() || !body.trim()}
          type="submit"
        >
          Entwurf prüfen
        </button>
      </form>
    );
  }

  return (
    <div className="ls-chat-ticket">
      <div className="ls-chat-ticket-header">
        <h3 className="ls-chat-ticket-title">Problem melden</h3>
        <button
          className="btn btn-link btn-sm"
          onClick={onClose}
          type="button"
        >
          Zurück zum Chat
        </button>
      </div>
      {content}
      {error && (
        <p className="ls-chat-ticket-warning" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
