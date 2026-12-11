import { LsApiError } from './error';
import {
  refusalOf,
  REQUEST_ACCESS_PATH,
  requestAccessUrl,
} from './permissions';
import { offerAccessRequest, REQUEST_ACCESS_DIALOG_ID } from './requestAccess';

const PAYLOAD = {
  detail: 'You are not allowed to do this.',
  action: 'game.score',
  scope: 'team:7',
};

function refused(status = 403, body: unknown = PAYLOAD) {
  return new LsApiError(status, `HTTP ${status}`, body);
}

describe('refusalOf', () => {
  it('reads action and scope from a 403', () => {
    expect(refusalOf(refused())).toEqual({ action: 'game.score', scope: 'team:7' });
    expect(refusalOf(refused(403, { ...PAYLOAD, scope: 'sys' }))).toEqual({
      action: 'game.score',
      scope: 'sys',
    });
  });

  it('reads the shapes the SPA adapters carry', () => {
    const want = { action: 'game.score', scope: 'team:7' };
    expect(refusalOf({ status: 403, body: PAYLOAD })).toEqual(want);
    expect(refusalOf({ response: { status: 403, data: PAYLOAD } })).toEqual(want);
    expect(refusalOf({ response: { status: 404, data: PAYLOAD } })).toBeNull();
    expect(refusalOf({ status: 404, body: PAYLOAD })).toBeNull();
    expect(refusalOf({ response: null, status: 403, body: PAYLOAD })).toEqual(want);
    expect(refusalOf('403')).toBeNull();
    expect(refusalOf(null)).toBeNull();
  });

  it('offers nothing on a 404, a 401, or a 403 without the payload', () => {
    expect(refusalOf(refused(404))).toBeNull();
    expect(refusalOf(refused(401))).toBeNull();
    expect(refusalOf(refused(403, { detail: 'x' }))).toBeNull();
    expect(refusalOf(refused(403, null))).toBeNull();
    expect(refusalOf(refused(403, { action: 1, scope: 'team:7' }))).toBeNull();
    expect(refusalOf(refused(403, { action: 'a', scope: 'game:1' }))).toBeNull();
    expect(refusalOf(new Error('boom'))).toBeNull();
    expect(refusalOf(undefined)).toBeNull();
  });
});

describe('requestAccessUrl', () => {
  it('prefills the right and the scope', () => {
    const refusal = { action: 'game.score', scope: 'team:7' };
    expect(requestAccessUrl(refusal)).toBe(
      `${REQUEST_ACCESS_PATH}?action=game.score&scope=team%3A7`
    );
    expect(requestAccessUrl(refusal, 'https://x.test')).toBe(
      `https://x.test${REQUEST_ACCESS_PATH}?action=game.score&scope=team%3A7`
    );
  });
});

describe('offerAccessRequest', () => {
  afterEach(() => {
    document.body.innerHTML = '';
  });

  it('opens one dialog, prefilled, and reuses it', () => {
    const shown = vi.fn();
    HTMLDialogElement.prototype.showModal = shown;
    expect(offerAccessRequest(refused())).toEqual({
      action: 'game.score',
      scope: 'team:7',
    });
    const dialog = document.getElementById(
      REQUEST_ACCESS_DIALOG_ID
    ) as HTMLDialogElement;
    expect(dialog.querySelector('a')?.getAttribute('href')).toBe(
      '/access/my/?action=game.score&scope=team%3A7'
    );
    expect(dialog.querySelector('p')?.textContent).toContain('„game.score“');
    expect(shown).toHaveBeenCalledTimes(1);

    offerAccessRequest(refused(403, { ...PAYLOAD, action: 'roster.edit' }), {
      label: () => 'Kader bearbeiten',
      baseURL: 'https://x.test',
    });
    expect(document.querySelectorAll(`#${REQUEST_ACCESS_DIALOG_ID}`)).toHaveLength(1);
    expect(dialog.querySelector('p')?.textContent).toContain('„Kader bearbeiten“');
    expect(dialog.querySelector('a')?.getAttribute('href')).toBe(
      'https://x.test/access/my/?action=roster.edit&scope=team%3A7'
    );
  });

  it('updates an open dialog instead of opening it twice', () => {
    const shown = vi.fn(function (this: HTMLDialogElement) {
      this.setAttribute('open', '');
    });
    HTMLDialogElement.prototype.showModal = shown;
    offerAccessRequest(refused());
    offerAccessRequest(refused(403, { ...PAYLOAD, action: 'roster.edit' }));
    expect(shown).toHaveBeenCalledTimes(1);
    const dialog = document.getElementById(
      REQUEST_ACCESS_DIALOG_ID
    ) as HTMLDialogElement;
    expect(dialog.querySelector('a')?.getAttribute('href')).toContain('roster.edit');
  });

  it('shows nothing for a 404', () => {
    expect(offerAccessRequest(refused(404))).toBeNull();
    expect(document.getElementById(REQUEST_ACCESS_DIALOG_ID)).toBeNull();
  });

  it('falls back to the open attribute without showModal, and closes', () => {
    const doc = document.implementation.createHTMLDocument('x');
    const proto = HTMLDialogElement.prototype as unknown as {
      showModal?: unknown;
    };
    const saved = proto.showModal;
    delete proto.showModal;
    try {
      offerAccessRequest(refused(), { doc });
    } finally {
      proto.showModal = saved;
    }
    const dialog = doc.getElementById(REQUEST_ACCESS_DIALOG_ID) as HTMLDialogElement;
    expect(dialog.hasAttribute('open')).toBe(true);
    dialog.close = vi.fn();
    (dialog.querySelector('button') as HTMLButtonElement).click();
    expect(dialog.close).toHaveBeenCalled();
  });
});
