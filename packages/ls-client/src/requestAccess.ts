/**
 * The shared "Request access" dialog of the SPAs (R6-6; R60, R70, D34).
 *
 * `offerAccessRequest(error)` opens a small native `<dialog>` when `error` is
 * a 403 that carries `{action, scope}` (`refusalOf`), and does nothing
 * otherwise, so an app can call it from every failed request: a 404, a 401 or
 * a 403 without the payload (the `people` area off) shows nothing. The dialog
 * names the refused right and links to the server page that files the
 * request with the right and scope filled in; the reason is given there.
 * Framework-free, so every SPA (React or not) uses the same one.
 */
import { refusalOf, requestAccessUrl } from './permissions';
import type { AccessRefusal } from './permissions';

export const REQUEST_ACCESS_DIALOG_ID = 'ls-request-access';

export interface RequestAccessOptions {
  /** Prefix for the request page, e.g. an absolute origin; default same-origin. */
  baseURL?: string;
  /** A readable name of the action; default the action key. */
  label?: (refusal: AccessRefusal) => string;
  doc?: Document;
}

function build(doc: Document): HTMLDialogElement {
  const dialog = doc.createElement('dialog');
  dialog.id = REQUEST_ACCESS_DIALOG_ID;
  dialog.setAttribute('aria-labelledby', `${REQUEST_ACCESS_DIALOG_ID}-title`);
  const title = doc.createElement('h2');
  title.id = `${REQUEST_ACCESS_DIALOG_ID}-title`;
  title.textContent = 'Dafür fehlt dir ein Recht';
  const text = doc.createElement('p');
  const link = doc.createElement('a');
  link.className = 'btn btn-primary';
  link.textContent = 'Zugang beantragen';
  const close = doc.createElement('button');
  close.type = 'button';
  close.className = 'btn btn-outline-secondary';
  close.textContent = 'Schließen';
  close.addEventListener('click', () => dialog.close());
  dialog.append(title, text, link, close);
  doc.body.append(dialog);
  return dialog;
}

/**
 * Offer a request for the refused right; returns the refusal it offered, or
 * `null` when `error` offers none (then nothing is shown).
 */
export function offerAccessRequest(
  error: unknown,
  options: RequestAccessOptions = {}
): AccessRefusal | null {
  const refusal = refusalOf(error);
  if (refusal === null) {
    return null;
  }
  const doc = options.doc ?? document;
  const dialog =
    (doc.getElementById(REQUEST_ACCESS_DIALOG_ID) as HTMLDialogElement | null) ??
    build(doc);
  const name = options.label ? options.label(refusal) : refusal.action;
  (dialog.querySelector('p') as HTMLParagraphElement).textContent =
    `Du kannst „${name}“ hier beantragen. Jemand aus deinem Team oder deiner Liga entscheidet.`;
  (dialog.querySelector('a') as HTMLAnchorElement).href = requestAccessUrl(
    refusal,
    options.baseURL
  );
  if (dialog.open) {
    return refusal; // already shown (two refusals at once): updated in place
  }
  if (typeof dialog.showModal === 'function') {
    dialog.showModal();
  } else {
    dialog.setAttribute('open', '');
  }
  return refusal;
}
