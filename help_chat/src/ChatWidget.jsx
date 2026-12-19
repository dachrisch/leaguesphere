import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { getJson, postJson } from './api.js';
import { fillTemplate } from './config.js';
import { MarkdownBlock, MarkdownText } from './markdown.jsx';
import {
  ALLOWED_IMAGE_TYPES,
  readAttachmentFiles,
} from './attachments.js';

export const STORAGE_KEY = 'leaguesphere.chat.conversation-id';

const MAX_NETWORK_ERRORS = 2;
const PHRASE_INTERVAL_MS = 1800;
const MAX_MESSAGE_LENGTH = 4000;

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
 * The caller passes react-i18next's `t` for the built-in login label; without
 * it (pure data use, tests) the key itself is returned.
 */
export function approvedLinks(data, t = (key) => key) {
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

  add(data.login_url, t('ui:links.loginAndContinue'), 'box-arrow-in-right');
  if (Array.isArray(data.suggestions)) {
    data.suggestions.forEach((suggestion) => {
      if (!suggestion || typeof suggestion !== 'object') return;
      add(suggestion.url, suggestion.title, 'journal-text');
    });
  }
  return links;
}

function turnsToMessages(turns, t) {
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
      links: approvedLinks(turn, t),
      attachments: Array.isArray(turn.attachments) ? turn.attachments : [],
      action: turn.action,
      ticket: turn.ticket,
      issue_number: turn.issue_number,
      issue_url: turn.issue_url,
      run_id: turn.run_id,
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

function Message({ busy, message, onAction, undone }) {
  const { t } = useTranslation();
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
        {/* eslint-disable-next-line no-restricted-syntax -- "Copilot" is a brand name, not translated */}
        {!isUser && <span className="ls-chat-author">Copilot</span>}
        <p className="ls-chat-text">
          {isUser ? (
            <MarkdownText text={message.text} />
          ) : (
            <MarkdownBlock text={message.text} />
          )}
        </p>
        {isUser && message.attachments.length > 0 && (
          <ul className="ls-chat-attachments">
            {message.attachments.map((file, index) => (
              <li className="ls-chat-attachment" key={`${file.name}-${index}`}>
                <img alt={file.name || t('ui:attachments.screenshotAlt')} src={file.data} />
              </li>
            ))}
          </ul>
        )}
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
        {message.action === 'ticket_review' && (
          <div className="ls-chat-ticket-actions">
            <button
              className="btn btn-primary btn-sm"
              disabled={busy}
              onClick={() => onAction('ticket_confirm')}
              type="button"
            >
              {t('ui:ticket.create')}
            </button>
            <button
              className="btn btn-outline-secondary btn-sm"
              disabled={busy}
              onClick={() => onAction('ticket_cancel')}
              type="button"
            >
              {t('ui:ticket.cancel')}
            </button>
          </div>
        )}
        {message.action === 'ticket_created' && (
          <div className="ls-chat-ticket-actions">
            {message.issue_url && (
              <a
                className="ls-chat-link"
                href={message.issue_url}
                rel="noopener noreferrer"
                target="_blank"
              >
                <i
                  aria-hidden="true"
                  className="bi bi-box-arrow-up-right me-1"
                />
                {t('ui:ticket.open')}
              </a>
            )}
            {undone ? (
              <span className="ls-chat-muted">{t('ui:ticket.closed')}</span>
            ) : (
              message.run_id && (
                <button
                  className="btn btn-outline-danger btn-sm"
                  disabled={busy}
                  onClick={() => onAction('ticket_undo', message.run_id)}
                  type="button"
                >
                  {t('ui:ticket.undo')}
                </button>
              )
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function EmptyState({ onPick, starters }) {
  const { t } = useTranslation();
  return (
    <div className="ls-chat-empty">
      <div aria-hidden="true" className="ls-chat-empty-icon">
        ⚽
      </div>
      <p className="ls-chat-empty-title">{t('ui:empty.title')}</p>
      <p className="ls-chat-empty-copy">{t('ui:empty.copy')}</p>
      <div className="ls-chat-starters">
        {starters.map((starter) => (
          <button
            className="ls-chat-starter"
            key={starter.message}
            onClick={() => onPick(starter)}
            type="button"
          >
            {starter.label}
          </button>
        ))}
      </div>
    </div>
  );
}

export default function ChatWidget({ config }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState([]);
  const [conversationId, setConversationId] = useState(null);
  const [question, setQuestion] = useState('');
  const [pending, setPending] = useState(false);
  const [phraseIndex, setPhraseIndex] = useState(0);
  const [status, setStatus] = useState('');
  const [ticketBusy, setTicketBusy] = useState(false);
  const [pendingAttachments, setPendingAttachments] = useState([]);
  const [attachmentError, setAttachmentError] = useState('');
  const [undoneRuns, setUndoneRuns] = useState([]);

  const thinkingPhrases = [
    t('ui:thinking.movingBall'),
    t('ui:thinking.buildingPlay'),
    t('ui:thinking.touchdown'),
  ];
  const starters = [
    {
      label: t('ui:starters.table.label'),
      message: t('ui:starters.table.message'),
    },
    {
      label: t('ui:starters.report.label'),
      message: t('ui:starters.report.message'),
      ticket: true,
    },
    {
      label: t('ui:starters.suggest.label'),
      message: t('ui:starters.suggest.message'),
      ticket: true,
    },
  ].filter((starter) => !starter.ticket || config.ticketEnabled);

  const launcherRef = useRef(null);
  const fileInputRef = useRef(null);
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
      () => setPhraseIndex((current) => (current + 1) % thinkingPhrases.length),
      PHRASE_INTERVAL_MS,
    );
    return () => window.clearInterval(timer);
    // The phrase list is rebuilt per render; only `pending` starts the cycle.
    // eslint-disable-next-line react-hooks/exhaustive-deps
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
        setMessages(turnsToMessages(data.turns, t));
        const pendingJob = data.pending_job;
        if (
          pendingJob &&
          Number.isInteger(pendingJob.job_id) &&
          pendingJob.job_id > 0 &&
          (pendingJob.state === 'queued' || pendingJob.state === 'running')
        ) {
          setPending(true);
          setPhraseIndex(0);
          setStatus(t('ui:status.preparingAnswer'));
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
        : t('error:reply.unavailable');
    addMessage({
      role: 'assistant',
      text: reply,
      links: approvedLinks(data, t),
      attachments: [],
      action: data.action,
      ticket: data.ticket,
      issue_number: data.issue_number,
      issue_url: data.issue_url,
      run_id: data.run_id,
    });
  }

  function addError(text) {
    addMessage({ role: 'assistant', text, error: true, links: [] });
  }

  async function addAttachmentFiles(event) {
    const files = Array.from(event.target.files);
    event.target.value = '';
    const { attachments, error } = await readAttachmentFiles(
      files,
      pendingAttachments.length,
      t,
    );
    setPendingAttachments((current) => [...current, ...attachments]);
    setAttachmentError(error);
  }

  function removeAttachment(index) {
    setPendingAttachments((current) =>
      current.filter((_, itemIndex) => itemIndex !== index),
    );
    setAttachmentError('');
  }

  async function undoTicket(runId) {
    setTicketBusy(true);
    setStatus(t('ui:status.closingTicket'));
    try {
      await postJson(fillTemplate(config.ticketUndoTemplate, runId), {});
      setUndoneRuns((current) => [...current, runId]);
      addAssistant({
        reply: t('ui:ticket.undoneReply'),
        action: 'ticket_undone',
      });
      setStatus(t('ui:status.ticketClosed'));
    } catch {
      addError(t('error:ticket.closeFailed'));
      setStatus(t('ui:status.ticketCloseFailed'));
    } finally {
      setTicketBusy(false);
    }
  }

  function handleTicketAction(action, runId) {
    if (action === 'ticket_undo') {
      undoTicket(runId);
      return;
    }
    const cancelling = action === 'ticket_cancel';
    sendMessage(cancelling ? t('ui:ticket.cancel') : t('ui:ticket.create'), {
      intent: cancelling ? 'ticket_cancel' : 'ticket_confirm',
    });
  }

  function failChat(text, generation) {
    if (generation !== generationRef.current) return;
    stopPolling();
    setPending(false);
    setStatus(t('ui:status.answerFailed'));
    addError(text);
  }

  function finishJob(data, generation) {
    if (generation !== generationRef.current) return;
    stopPolling();
    setPending(false);
    if (data.stage === 'done') {
      addAssistant(data);
      setStatus(t('ui:status.answerReceived'));
      return;
    }
    setStatus(t('ui:status.answerFailed'));
    addError(t('error:reply.failed'));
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
          t('error:reply.timeout'),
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
          t('error:chat.unreachable'),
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

  async function sendMessage(message, options = {}) {
    if (!message || pending || submittingRef.current) return;
    const sentAttachments = options.attachments || [];
    submittingRef.current = true;
    const generation = generationRef.current;
    setQuestion('');
    setPendingAttachments([]);
    setPending(true);
    setPhraseIndex(0);
    setStatus(t('ui:status.messageSent'));
    addMessage({
      role: 'user',
      text: message,
      links: [],
      attachments: sentAttachments,
    });

    const body = {
      message,
      page_url: window.location.href,
      attachments: sentAttachments.map((file) => ({
        name: file.name,
        content_type: file.content_type,
        data: file.data,
      })),
      ...(options.intent ? { intent: options.intent } : {}),
    };

    try {
      let id = conversationId;
      if (id === null) {
        id = await createConversation();
        if (generation !== generationRef.current) return;
      }

      let data;
      try {
        data = await postJson(fillTemplate(config.messageUrlTemplate, id), body);
      } catch (error) {
        if (generation !== generationRef.current) return;
        if (error.status !== 404 && error.status !== 409) throw error;
        // The stored conversation expired or was closed elsewhere: start a
        // fresh one and resend once instead of failing the user's question.
        forgetConversationId();
        setConversationId(null);
        id = await createConversation();
        if (generation !== generationRef.current) return;
        data = await postJson(fillTemplate(config.messageUrlTemplate, id), body);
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
        t('error:chat.unreachable'),
        generation,
      );
    } finally {
      submittingRef.current = false;
    }
  }

  function send(event) {
    event.preventDefault();
    sendMessage(question.trim(), { attachments: pendingAttachments });
  }

  async function startNewConversation() {
    const previousId = conversationId;
    generationRef.current += 1;
    stopPolling();
    submittingRef.current = false;
    setPending(false);
    setTicketBusy(false);
    setPendingAttachments([]);
    setAttachmentError('');
    setUndoneRuns([]);
    setPhraseIndex(0);
    setConversationId(null);
    forgetConversationId();
    setMessages([]);
    setQuestion('');
    setStatus(t('ui:status.newConversation'));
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
    sendMessage(starter.message);
  }

  const visibleMessages = messages.map((message, index) => (
    <Message
      busy={ticketBusy}
      key={message.key ?? `history-${index}`}
      message={message}
      onAction={handleTicketAction}
      undone={message.run_id ? undoneRuns.includes(message.run_id) : false}
    />
  ));

  return (
    <>
      <button
        aria-controls={open ? 'ls-chat-panel' : undefined}
        aria-expanded={open}
        aria-label={open ? t('ui:launcher.close') : t('ui:launcher.open')}
        className="ls-chat-launcher"
        onClick={open ? closePanel : () => setOpen(true)}
        ref={launcherRef}
        type="button"
      >
        <i aria-hidden="true" className="bi bi-chat-dots-fill" />
        <span>{t('ui:launcher.label')}</span>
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
                  {t('ui:header.title')}
                </h2>
                <p className="ls-chat-subtitle">{t('ui:header.subtitle')}</p>
              </div>
            </div>
            <div className="ls-chat-header-actions">
              <button
                className="ls-chat-new"
                onClick={startNewConversation}
                type="button"
              >
                {t('ui:header.newConversation')}
              </button>
              <button
                aria-label={t('ui:header.close')}
                className="ls-chat-close"
                onClick={closePanel}
                type="button"
              >
                <i aria-hidden="true" className="bi bi-x-lg" />
              </button>
            </div>
          </header>

          <div
            aria-label={t('ui:conversation.ariaLabel')}
            aria-live="polite"
            aria-relevant="additions"
            className="ls-chat-body"
            ref={messagesRef}
            role="log"
          >
            {messages.length === 0 && !pending && (
              <EmptyState onPick={pickStarter} starters={starters} />
            )}
            {visibleMessages}
            {pending && (
              <div className="ls-chat-thinking">
                <FootballSpinner />
                <span className="ls-chat-thinking-text">
                  {thinkingPhrases[phraseIndex]}
                </span>
              </div>
            )}
          </div>

          <p aria-live="polite" className="ls-chat-sr-only" role="status">
            {status}
          </p>

          <form className="ls-chat-composer" onSubmit={send}>
            <label className="visually-hidden" htmlFor="ls-chat-input">
              {t('ui:composer.questionLabel')}
            </label>
            {pendingAttachments.length > 0 && (
              <ul className="ls-chat-attachments ls-chat-attachments--composer">
                {pendingAttachments.map((file, index) => (
                  <li
                    className="ls-chat-attachment"
                    key={`${file.name}-${index}`}
                  >
                    <img alt={file.name} src={file.data} />
                    <button
                      aria-label={t('ui:attachments.remove', {
                        name: file.name,
                      })}
                      className="ls-chat-attachment-remove"
                      onClick={() => removeAttachment(index)}
                      type="button"
                    >
                      <i aria-hidden="true" className="bi bi-x-lg" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
            {attachmentError && (
              <p className="ls-chat-attachment-error" role="alert">
                {attachmentError}
              </p>
            )}
            <textarea
              className="ls-chat-input"
              id="ls-chat-input"
              maxLength={MAX_MESSAGE_LENGTH}
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={onComposerKeyDown}
              placeholder={t('ui:composer.placeholder')}
              ref={inputRef}
              rows={2}
              value={question}
            />
            <div className="ls-chat-composer-actions">
              <span className="ls-chat-hint">{t('ui:composer.hint')}</span>
              <div className="ls-chat-composer-buttons">
                <input
                  accept={ALLOWED_IMAGE_TYPES.join(',')}
                  aria-label={t('ui:composer.selectScreenshot')}
                  className="visually-hidden"
                  multiple
                  onChange={addAttachmentFiles}
                  ref={fileInputRef}
                  type="file"
                />
                <button
                  aria-label={t('ui:composer.attachScreenshot')}
                  className="btn btn-outline-secondary ls-chat-attach"
                  onClick={() => fileInputRef.current?.click()}
                  type="button"
                >
                  <i aria-hidden="true" className="bi bi-paperclip" />
                </button>
                <button
                  className="btn btn-primary ls-chat-send"
                  disabled={pending || !question.trim()}
                  type="submit"
                >
                  {pending ? t('ui:composer.waiting') : t('ui:composer.send')}
                  <i aria-hidden="true" className="bi bi-send-fill ms-1" />
                </button>
              </div>
            </div>
          </form>

        </section>
      )}
    </>
  );
}
