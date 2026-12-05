export const DEFAULT_POLL_MAX_ATTEMPTS = 45;
export const DEFAULT_POLL_BASE_DELAY_MS = 1000;
export const DEFAULT_POLL_MAX_DELAY_MS = 5000;

const REQUIRED_URLS = [
  'conversationsUrl',
  'conversationUrlTemplate',
  'messageUrlTemplate',
  'closeUrlTemplate',
  'jobUrlTemplate',
];

function positiveInteger(value, fallback) {
  const parsed = Number(value);
  return Number.isFinite(parsed) && parsed > 0 ? Math.round(parsed) : fallback;
}

/**
 * Read the widget configuration written by the Django template.
 *
 * The template owns every endpoint so the bundle never hard-codes a URL or
 * invents an API route. A missing mount or endpoint returns null, which keeps
 * the widget from booting into a broken state.
 */
export function readWidgetConfig(doc = document) {
  const root = doc.getElementById('help-chat');
  if (!root) return null;
  const data = root.dataset;
  if (REQUIRED_URLS.some((key) => !data[key])) return null;
  return {
    conversationsUrl: data.conversationsUrl,
    conversationUrlTemplate: data.conversationUrlTemplate,
    messageUrlTemplate: data.messageUrlTemplate,
    closeUrlTemplate: data.closeUrlTemplate,
    jobUrlTemplate: data.jobUrlTemplate,
    authenticated: data.authenticated === '1',
    ticketEnabled: data.ticketEnabled === '1',
    ticketDraftUrl: data.ticketDraftUrl || '',
    ticketConfirmTemplate: data.ticketConfirmTemplate || '',
    ticketUndoTemplate: data.ticketUndoTemplate || '',
    pollMaxAttempts: positiveInteger(
      data.pollMaxAttempts,
      DEFAULT_POLL_MAX_ATTEMPTS,
    ),
    pollBaseDelayMs: positiveInteger(
      data.pollBaseDelayMs,
      DEFAULT_POLL_BASE_DELAY_MS,
    ),
    pollMaxDelayMs: positiveInteger(
      data.pollMaxDelayMs,
      DEFAULT_POLL_MAX_DELAY_MS,
    ),
  };
}

/** Fill a Django URL template such as `/api/chat/jobs/0/`. */
export function fillTemplate(template, id) {
  if (typeof template !== 'string' || template.length === 0) return '';
  if (template.includes('/0/')) {
    return template.replace('/0/', `/${encodeURIComponent(String(id))}/`);
  }
  return template.replace('0', encodeURIComponent(String(id)));
}
