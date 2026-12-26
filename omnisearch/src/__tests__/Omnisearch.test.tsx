import { act, createEvent, fireEvent, render, screen } from '@testing-library/react';
import { I18nextProvider } from 'react-i18next';
import { testConfig } from 'ls-i18n';
import type { Fetcher } from 'ls-client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Mock } from 'vitest';

import { Omnisearch } from '../Omnisearch';
import type {
  NavSearchGroup,
  NavSearchItem,
  NavSearchResponse,
} from '../api';
import { fetchNavSearch } from '../api';
import { resources } from '../i18n/config';
import i18n from '../i18n/testConfig';
import { RECENT_KEY } from '../recent';

vi.mock('../api', () => ({
  fetchNavSearch: vi.fn(),
}));

const fetchMock = vi.mocked(fetchNavSearch);

function item(overrides: Partial<NavSearchItem> = {}): NavSearchItem {
  return {
    id: 'page-1',
    kind: 'page',
    label: 'Übersicht',
    sublabel: 'Spieltage',
    url: '/gamedays/',
    method: 'get',
    ...overrides,
  };
}

function group(
  key: NavSearchGroup['key'],
  label: string,
  items: NavSearchItem[]
): NavSearchGroup {
  return { key, label, items };
}

function response(
  groups: NavSearchGroup[],
  total = groups.reduce((sum, entry) => sum + entry.items.length, 0)
): NavSearchResponse {
  return { query: 'q', groups, total };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

const FULL_GROUPS = [
  group('pages', 'Seiten', [
    item({ id: 'page-1', label: 'Übersicht', sublabel: 'Spieltage' }),
  ]),
  group('actions', 'Aktionen', [
    item({
      id: 'action-1',
      kind: 'action',
      label: 'Saison wechseln',
      sublabel: 'Aktionen',
      url: '/gamedays/',
    }),
  ]),
  group('entities', 'Spieltage & Teams', [
    item({
      id: 'team-1',
      kind: 'team',
      label: 'Zenith Dragons',
      sublabel: 'Team',
      url: '/teams/1/',
    }),
    item({
      id: 'gameday-1',
      kind: 'gameday',
      label: 'Dragons Cup',
      sublabel: '15.06.2026 · Testliga',
      url: '/gamedays/5/',
    }),
  ]),
  group('account', 'Konto', [
    item({
      id: 'account-help',
      kind: 'account',
      label: 'Hilfe',
      sublabel: 'Konto',
      url: '/help/',
    }),
  ]),
];

let navigate: Mock<(url: string) => void>;
let submitPost: Mock<(url: string) => void>;
let fetcher: Fetcher;

function renderWidget(
  overrides: Partial<React.ComponentProps<typeof Omnisearch>> = {},
  i18nInstance: typeof i18n = i18n
) {
  const props: React.ComponentProps<typeof Omnisearch> = {
    endpoint: '/api/nav/search/',
    fetcher,
    navigate,
    submitPost,
    ...overrides,
  };
  return render(
    <I18nextProvider i18n={i18nInstance}>
      <Omnisearch {...props} />
    </I18nextProvider>
  );
}

function combobox(): HTMLInputElement {
  return screen.getByRole('combobox') as HTMLInputElement;
}

async function flushMicrotasks(): Promise<void> {
  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
  });
}

async function advance(ms: number): Promise<void> {
  await act(async () => {
    vi.advanceTimersByTime(ms);
  });
  await flushMicrotasks();
}

async function typeQuery(value: string): Promise<void> {
  fireEvent.change(combobox(), { target: { value } });
  await flushMicrotasks();
}

async function resolveSearch(
  search: ReturnType<typeof deferred<NavSearchResponse>>,
  body: NavSearchResponse
): Promise<void> {
  await act(async () => {
    search.resolve(body);
  });
  await flushMicrotasks();
}

beforeEach(() => {
  vi.useFakeTimers();
  fetchMock.mockReset();
  navigate = vi.fn<(url: string) => void>();
  submitPost = vi.fn<(url: string) => void>();
  fetcher = vi.fn() as unknown as Fetcher;
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  window.history.replaceState(null, '', '/');
});

function mockViewport(mobile: boolean) {
  return vi.spyOn(window, 'matchMedia').mockImplementation(
    (query: string) =>
      ({
        matches: mobile,
        media: query,
        onchange: null,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        addListener: vi.fn(),
        removeListener: vi.fn(),
        dispatchEvent: vi.fn(),
      }) as MediaQueryList
  );
}

describe('Omnisearch shell and states', () => {
  it('renders the combobox, opens on focus/click, closes on Escape and outside mousedown', async () => {
    mockViewport(false);
    renderWidget();
    expect(combobox()).toHaveAttribute('aria-label', 'Suche');
    expect(combobox()).toHaveAttribute('aria-expanded', 'false');
    expect(combobox()).toHaveAttribute('aria-haspopup', 'listbox');
    expect(combobox()).toHaveAttribute('placeholder', 'Suchen: Seiten, Teams, Spieltage, Aktionen');
    expect(combobox()).toHaveAttribute('name', 'q');
    expect(screen.getByText('Strg K')).toBeInTheDocument();
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();

    fireEvent.focus(combobox());
    expect(combobox()).toHaveAttribute('aria-expanded', 'false');

    fetchMock.mockReturnValue(deferred<NavSearchResponse>().promise);
    await typeQuery('x');
    expect(combobox()).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('status')).toHaveTextContent('Suche läuft …');
    expect(screen.getByRole('listbox')).toHaveAttribute(
      'aria-label',
      'Suchergebnisse'
    );

    const escape = createEvent.keyDown(combobox(), { key: 'Escape' });
    fireEvent(combobox(), escape);
    expect(escape.defaultPrevented).toBe(true);
    expect(combobox()).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
    fireEvent.keyDown(combobox(), { key: 'Escape' });
    expect(combobox()).toHaveAttribute('aria-expanded', 'false');

    fireEvent.click(combobox());
    expect(combobox()).toHaveAttribute('aria-expanded', 'true');
    fireEvent.mouseDown(combobox());
    expect(combobox()).toHaveAttribute('aria-expanded', 'true');
    fireEvent.keyDown(combobox(), { key: 'a' });
    expect(combobox()).toHaveAttribute('aria-expanded', 'true');
    fireEvent.mouseDown(document.body);
    expect(combobox()).toHaveAttribute('aria-expanded', 'false');
  });

  it('uses a short placeholder below 1200px and follows the viewport', () => {
    let mobile = true;
    let onChange = () => {};
    const removeEventListener = vi.fn();
    vi.spyOn(window, 'matchMedia').mockImplementation(
      () =>
        ({
          get matches() {
            return mobile;
          },
          addEventListener: (_type: string, listener: () => void) => {
            onChange = listener;
          },
          removeEventListener,
        }) as unknown as MediaQueryList
    );
    const view = renderWidget();
    expect(combobox()).toHaveAttribute('placeholder', 'Seite, Team, Spieltag');

    mobile = false;
    act(() => onChange());
    expect(combobox()).toHaveAttribute(
      'placeholder',
      'Suchen: Seiten, Teams, Spieltage, Aktionen'
    );
    view.unmount();
    expect(removeEventListener).toHaveBeenCalledWith('change', onChange);
  });

  it('shows Zuletzt besucht from localStorage for an empty query', async () => {
    const recent = [
      { id: 'old-1', label: 'Alte Seite', url: '/old/', lang: 'de' },
      { id: 'old-2', label: 'Zweite Seite', url: '/second/', lang: 'de' },
    ];
    window.localStorage.setItem(RECENT_KEY, JSON.stringify(recent));

    renderWidget();
    fireEvent.focus(combobox());
    expect(combobox()).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText('Zuletzt besucht')).toBeInTheDocument();
    const options = screen.getAllByRole('option');
    expect(options).toHaveLength(2);
    expect(options[0]).toHaveAttribute('aria-selected', 'false');
    expect(options[0]).toHaveTextContent('Alte Seite');
    expect(combobox()).not.toHaveAttribute('aria-activedescendant');
    expect(fetchMock).not.toHaveBeenCalled();

    fireEvent.click(options[1]);
    expect(navigate).toHaveBeenCalledWith('/second/');
    const stored = JSON.parse(
      window.localStorage.getItem(RECENT_KEY) || '[]'
    ) as Array<Record<string, unknown>>;
    expect(stored[0]).toEqual({
      id: 'old-2',
      label: 'Zweite Seite',
      url: '/second/',
      lang: 'de',
    });
  });

  it('selects nothing for an empty query until an arrow key is pressed', () => {
    window.localStorage.setItem(
      RECENT_KEY,
      JSON.stringify([
        { id: 'old-1', label: 'Alte Seite', url: '/old/', lang: 'de' },
        { id: 'old-2', label: 'Zweite Seite', url: '/second/', lang: 'de' },
        { id: 'old-3', label: 'Dritte Seite', url: '/third/', lang: 'de' },
      ])
    );
    renderWidget();
    const selected = () =>
      screen
        .getAllByRole('option')
        .filter((option) => option.getAttribute('aria-selected') === 'true')
        .map((option) => option.textContent);

    fireEvent.focus(combobox());
    expect(selected()).toEqual([]);
    fireEvent.keyDown(combobox(), { key: 'Enter' });
    expect(navigate).not.toHaveBeenCalled();
    expect(combobox()).toHaveAttribute('aria-expanded', 'true');

    fireEvent.keyDown(combobox(), { key: 'ArrowDown' });
    expect(selected()).toEqual(['Alte Seite']);
    expect(combobox()).toHaveAttribute(
      'aria-activedescendant',
      screen.getAllByRole('option')[0].id
    );

    // Closing forgets the choice, so reopening starts calm again.
    fireEvent.keyDown(combobox(), { key: 'Escape' });
    fireEvent.click(combobox());
    expect(selected()).toEqual([]);

    fireEvent.keyDown(combobox(), { key: 'ArrowUp' });
    expect(selected()).toEqual(['Dritte Seite']);
    fireEvent.mouseDown(document.body);
    fireEvent.click(combobox());
    expect(selected()).toEqual([]);

    fireEvent.mouseEnter(screen.getAllByRole('option')[1]);
    expect(selected()).toEqual([]);

    fireEvent.keyDown(combobox(), { key: 'ArrowUp' });
    fireEvent.keyDown(combobox(), { key: 'ArrowUp' });
    fireEvent.keyDown(combobox(), { key: 'Enter' });
    expect(navigate).toHaveBeenCalledWith('/second/');
  });

  it('handles missing storage for recents without crashing', () => {
    window.localStorage.setItem(
      RECENT_KEY,
      JSON.stringify([{ id: 'a', label: 'A', url: '/a/', lang: 'de' }])
    );
    renderWidget({ storage: null });
    fireEvent.focus(combobox());
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
    expect(combobox()).toHaveAttribute('aria-expanded', 'false');
  });

  it('debounces 150 ms, cancels stale requests and renders grouped results', async () => {
    const first = deferred<NavSearchResponse>();
    fetchMock.mockReturnValue(first.promise);
    renderWidget();

    await typeQuery('dragons');
    expect(screen.getByRole('status')).toHaveTextContent('Suche läuft …');
    expect(fetchMock).not.toHaveBeenCalled();
    await advance(149);
    expect(fetchMock).not.toHaveBeenCalled();
    await advance(1);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [endpoint, query, options] = fetchMock.mock.calls[0];
    expect(endpoint).toBe('/api/nav/search/');
    expect(query).toBe('dragons');
    expect(options?.fetcher).toBe(fetcher);
    expect(options?.signal).toBeInstanceOf(AbortSignal);

    const second = deferred<NavSearchResponse>();
    fetchMock.mockReturnValue(second.promise);
    await typeQuery('dragons cup');
    expect(fetchMock.mock.calls[0][2]?.signal?.aborted).toBe(true);
    await advance(150);
    expect(fetchMock).toHaveBeenCalledTimes(2);

    await resolveSearch(first, response(FULL_GROUPS));
    expect(screen.getByRole('status')).toHaveTextContent('Suche läuft …');

    await resolveSearch(second, response(FULL_GROUPS));
    for (const label of ['Seiten', 'Aktionen', 'Spieltage & Teams', 'Konto']) {
      expect(screen.getAllByText(label).length).toBeGreaterThan(0);
    }
    const optionsList = screen.getAllByRole('option');
    expect(optionsList).toHaveLength(5);
    expect(optionsList[0]).toHaveAttribute('aria-selected', 'true');
    expect(optionsList[1]).toHaveAttribute('aria-selected', 'false');
    expect(optionsList[2]).toHaveTextContent('Zenith Dragons');
    expect(optionsList[2]).toHaveTextContent('Team');
    expect(combobox()).toHaveAttribute('aria-activedescendant', optionsList[0].id);
    expect(
      screen.getByText(
        '↑↓ auswählen · ↵ öffnen · Esc schließen · 5 Treffer'
      )
    ).toBeInTheDocument();
  });

  it('clears the panel back to idle when the query is emptied', async () => {
    const search = deferred<NavSearchResponse>();
    fetchMock.mockReturnValue(search.promise);
    renderWidget();
    await typeQuery('x');
    await advance(150);
    await resolveSearch(
      search,
      response([group('pages', 'Seiten', [item({ label: 'Treffer' })])])
    );
    expect(screen.getByText('Treffer')).toBeInTheDocument();

    fireEvent.change(combobox(), { target: { value: '   ' } });
    await flushMicrotasks();
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
    expect(combobox()).toHaveAttribute('aria-expanded', 'false');
  });

  it('clears the previous debounce timer when typing quickly', async () => {
    fetchMock.mockReturnValue(
      Promise.resolve(
        response([group('pages', 'Seiten', [item({ label: 'Neu' })])])
      )
    );
    renderWidget();
    await typeQuery('a');
    await typeQuery('ab');
    await advance(150);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][1]).toBe('ab');
    await flushMicrotasks();
    expect(screen.getByText('Neu')).toBeInTheDocument();
  });

  it('filters empty groups and ignores stale rejected requests', async () => {
    const first = deferred<NavSearchResponse>();
    fetchMock.mockReturnValue(first.promise);
    renderWidget();
    await typeQuery('a');
    await advance(150);

    const second = deferred<NavSearchResponse>();
    fetchMock.mockReturnValue(second.promise);
    await typeQuery('ab');
    await act(async () => {
      first.reject(new Error('stale'));
    });
    await flushMicrotasks();
    expect(screen.getByText('Suche läuft …')).toBeInTheDocument();
    await advance(150);
    await resolveSearch(
      second,
      response([
        group('pages', 'Seiten', [item({ label: 'Treffer' })]),
        group('actions', 'Aktionen', []),
      ])
    );
    expect(screen.getByText('Treffer')).toBeInTheDocument();
    expect(screen.queryByText('Aktionen')).not.toBeInTheDocument();
  });

  it('shows the error state for malformed responses and network errors', async () => {
    const search = deferred<NavSearchResponse>();
    fetchMock.mockReturnValue(search.promise);
    renderWidget();
    await typeQuery('kaputt');
    await advance(150);
    await resolveSearch(search, {
      query: 'kaputt',
      groups: null,
      total: 0,
    } as unknown as NavSearchResponse);
    expect(screen.getByRole('alert')).toHaveTextContent(
      'Suche gerade nicht verfügbar'
    );
    expect(screen.queryByText(/Treffer/)).not.toBeInTheDocument();

    const failing = deferred<NavSearchResponse>();
    fetchMock.mockReturnValue(failing.promise);
    await typeQuery('netz');
    await advance(150);
    await act(async () => {
      failing.reject(new Error('network'));
    });
    await flushMicrotasks();
    expect(screen.getByRole('alert')).toHaveTextContent(
      'Suche gerade nicht verfügbar'
    );
  });

  it('shows the no-hits state with a pointer to Alle Bereiche', async () => {
    const search = deferred<NavSearchResponse>();
    fetchMock.mockReturnValue(search.promise);
    renderWidget();
    await typeQuery('zzz');
    await advance(150);
    await resolveSearch(search, response([], 0));

    expect(screen.getByText('Keine Treffer für „zzz“')).toBeInTheDocument();
    expect(
      screen.getByText('Sieh in „Alle Bereiche“ nach.')
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        '↑↓ auswählen · ↵ öffnen · Esc schließen · 0 Treffer'
      )
    ).toBeInTheDocument();
    expect(screen.queryAllByRole('option')).toHaveLength(0);
    expect(combobox()).not.toHaveAttribute('aria-activedescendant');

    fireEvent.keyDown(combobox(), { key: 'ArrowDown' });
    fireEvent.keyDown(combobox(), { key: 'ArrowUp' });
    fireEvent.keyDown(combobox(), { key: 'Enter' });
    expect(navigate).not.toHaveBeenCalled();
  });

  it('renders English strings from the active i18n instance', async () => {
    mockViewport(false);
    const english = await testConfig({
      resources,
      lng: 'en',
      fallbackLng: 'de',
      namespaces: ['ui'],
      detectionOrder: [],
    });
    const search = deferred<NavSearchResponse>();
    fetchMock.mockReturnValue(search.promise);
    renderWidget({}, english);
    expect(combobox()).toHaveAttribute(
      'placeholder',
      'Search: pages, teams, gamedays, actions'
    );
    expect(screen.getByText('Ctrl K')).toBeInTheDocument();
    expect(screen.getByText('Cancel')).toBeInTheDocument();

    await typeQuery('zzz');
    expect(screen.getByRole('status')).toHaveTextContent('Searching …');
    await advance(150);
    await resolveSearch(search, response([], 0));
    expect(screen.getByText('No results for “zzz”')).toBeInTheDocument();
    expect(screen.getByText('Try “All areas” instead.')).toBeInTheDocument();
  });

  it('closes from the mobile Abbrechen action and triggers the header close control', async () => {
    renderWidget();
    fetchMock.mockReturnValue(deferred<NavSearchResponse>().promise);
    await typeQuery('x');
    fireEvent.click(screen.getByRole('button', { name: 'Abbrechen' }));
    expect(combobox()).toHaveAttribute('aria-expanded', 'false');

    const closeButton = document.createElement('button');
    closeButton.setAttribute('data-search-close', '');
    const closeClick = vi.fn();
    closeButton.addEventListener('click', closeClick);
    document.body.appendChild(closeButton);
    fireEvent.click(screen.getByRole('button', { name: 'Abbrechen' }));
    expect(closeClick).toHaveBeenCalledTimes(1);
  });
});

describe('Omnisearch keyboard, selection and recents', () => {
  const TWO_ITEMS = response([
    group('pages', 'Seiten', [
      item({ id: 'page-1', kind: 'page', label: 'Eins', url: '/one/' }),
      item({
        id: 'team-1',
        kind: 'team',
        label: 'Zwei',
        url: '/two/',
      }),
    ]),
  ]);

  async function showTwoItems() {
    const search = deferred<NavSearchResponse>();
    fetchMock.mockReturnValue(search.promise);
    const view = renderWidget();
    await typeQuery('zwei');
    await advance(150);
    await resolveSearch(search, TWO_ITEMS);
    return view;
  }

  it('navigates options with ArrowUp/ArrowDown, wraps and selects with Enter', async () => {
    await showTwoItems();
    const options = screen.getAllByRole('option');
    expect(options[0]).toHaveAttribute('aria-selected', 'true');

    fireEvent.keyDown(combobox(), { key: 'ArrowUp' });
    expect(screen.getAllByRole('option')[1]).toHaveAttribute(
      'aria-selected',
      'true'
    );
    expect(combobox()).toHaveAttribute(
      'aria-activedescendant',
      screen.getAllByRole('option')[1].id
    );

    fireEvent.keyDown(combobox(), { key: 'ArrowDown' });
    expect(screen.getAllByRole('option')[0]).toHaveAttribute(
      'aria-selected',
      'true'
    );

    // Hover is only a background: it never moves the keyboard selection.
    fireEvent.mouseEnter(screen.getAllByRole('option')[1]);
    expect(screen.getAllByRole('option')[0]).toHaveAttribute(
      'aria-selected',
      'true'
    );
    fireEvent.keyDown(combobox(), { key: 'ArrowDown' });
    const mouseDown = createEvent.mouseDown(screen.getAllByRole('option')[1]);
    fireEvent(screen.getAllByRole('option')[1], mouseDown);
    expect(mouseDown.defaultPrevented).toBe(true);

    fireEvent.keyDown(combobox(), { key: 'Enter' });
    expect(navigate).toHaveBeenCalledWith('/two/');
    expect(combobox()).toHaveAttribute('aria-expanded', 'false');
    const stored = JSON.parse(
      window.localStorage.getItem(RECENT_KEY) || '[]'
    );
    expect(stored).toEqual([
      { id: 'team-1', label: 'Zwei', url: '/two/', lang: 'de' },
    ]);
  });

  it('does not open Enter when there is no active result', async () => {
    renderWidget();
    fetchMock.mockReturnValue(deferred<NavSearchResponse>().promise);
    fireEvent.keyDown(combobox(), { key: 'Enter' });
    expect(navigate).not.toHaveBeenCalled();

    await typeQuery('x');
    fireEvent.keyDown(combobox(), { key: 'Enter' });
    expect(navigate).not.toHaveBeenCalled();
  });

  it('submits POST items as forms and does not remember them', async () => {
    const search = deferred<NavSearchResponse>();
    fetchMock.mockReturnValue(search.promise);
    renderWidget();
    await typeQuery('abmelden');
    await advance(150);
    await resolveSearch(
      search,
      response([
        group('account', 'Konto', [
          item({
            id: 'account-logout',
            kind: 'account',
            label: 'Abmelden',
            sublabel: 'Konto',
            url: '/logout/',
            method: 'post',
          }),
        ]),
      ])
    );
    fireEvent.click(screen.getByRole('option'));
    expect(submitPost).toHaveBeenCalledWith('/logout/');
    expect(navigate).not.toHaveBeenCalled();
    expect(window.localStorage.getItem(RECENT_KEY)).toBe('[]');
  });

  it('keeps the recents after any other POST item', async () => {
    window.localStorage.setItem(
      RECENT_KEY,
      JSON.stringify([{ id: 'a', label: 'A', url: '/a/', lang: 'de' }])
    );
    const search = deferred<NavSearchResponse>();
    fetchMock.mockReturnValue(search.promise);
    renderWidget();
    await typeQuery('liga');
    await advance(150);
    await resolveSearch(
      search,
      response([
        group('actions', 'Aktionen', [
          item({ kind: 'action', url: '/access/switch-league/', method: 'post' }),
        ]),
      ])
    );
    fireEvent.click(screen.getByRole('option'));
    expect(submitPost).toHaveBeenCalledWith('/access/switch-league/');
    expect(window.localStorage.getItem(RECENT_KEY)).toContain('/a/');
  });

  it.each([
    ['form', '<form action="/logout/" method="post"><button></button></form>'],
    ['link', '<a href="/officials/gameday/sign-up/logout/">Abmelden</a>'],
  ])('forgets the recents on logout by %s', (_kind, html) => {
    window.localStorage.setItem(
      RECENT_KEY,
      JSON.stringify([{ id: 'a', label: 'A', url: '/a/', lang: 'de' }])
    );
    renderWidget();
    fireEvent.focus(combobox());
    fireEvent.keyDown(combobox(), { key: 'ArrowDown' });
    const box = document.createElement('div');
    // Another form or a non-form submit changes nothing.
    box.innerHTML = `<form class="other" action="/search/"></form>${html}`;
    document.body.appendChild(box);
    fireEvent.submit(box.querySelector('.other')!);
    fireEvent.submit(box);
    expect(screen.getAllByRole('option')).toHaveLength(1);

    box.addEventListener('click', (event) => event.preventDefault());
    const link = box.querySelector('a');
    if (link) {
      fireEvent.click(link);
    } else {
      fireEvent.submit(box.querySelector('form:not(.other)')!);
    }
    expect(window.localStorage.getItem(RECENT_KEY)).toBe('[]');
    expect(screen.queryAllByRole('option')).toHaveLength(0);
  });

  it('removes stored people from the browser on load', () => {
    window.localStorage.setItem(
      RECENT_KEY,
      JSON.stringify([
        { id: 'p', label: 'Erika Muster', url: '/roster/player/7/', lang: 'de' },
        { id: 'a', label: 'A', url: '/a/', lang: 'de' },
      ])
    );
    renderWidget();
    expect(window.localStorage.getItem(RECENT_KEY)).toBe(
      JSON.stringify([{ id: 'a', label: 'A', url: '/a/', lang: 'de' }])
    );
  });

  it('reopens on the first hit and scrolls the active option into view', async () => {
    const scroll = vi
      .spyOn(Element.prototype, 'scrollIntoView')
      .mockImplementation(() => {});
    await showTwoItems();
    expect(scroll).not.toHaveBeenCalled();
    const selected = () =>
      screen.getByRole('option', { selected: true }).textContent;

    fireEvent.keyDown(combobox(), { key: 'ArrowDown' });
    expect(selected()).toContain('Zwei');
    expect(scroll).toHaveBeenLastCalledWith({ block: 'nearest' });
    expect(scroll.mock.contexts[0]).toBe(
      screen.getByRole('option', { selected: true })
    );

    fireEvent.keyDown(combobox(), { key: 'Escape' });
    fireEvent.keyDown(combobox(), { key: 'ArrowDown' });
    expect(selected()).toContain('Eins');
    fireEvent.keyDown(combobox(), { key: 'Escape' });
    fireEvent.keyDown(combobox(), { key: 'ArrowUp' });
    expect(selected()).toContain('Zwei');
  });

  it('remembers pages/teams/gamedays but not actions or account links', async () => {
    const search = deferred<NavSearchResponse>();
    fetchMock.mockReturnValue(search.promise);
    renderWidget();
    await typeQuery('alles');
    await advance(150);
    await resolveSearch(search, response(FULL_GROUPS));

    fireEvent.click(screen.getAllByRole('option')[1]);
    expect(navigate).toHaveBeenLastCalledWith('/gamedays/');
    expect(window.localStorage.getItem(RECENT_KEY)).toBeNull();

    fireEvent.click(combobox());
    fireEvent.click(screen.getAllByRole('option')[4]);
    expect(navigate).toHaveBeenLastCalledWith('/help/');
    expect(window.localStorage.getItem(RECENT_KEY)).toBeNull();

    fireEvent.click(combobox());
    fireEvent.click(screen.getAllByRole('option')[0]);
    expect(navigate).toHaveBeenLastCalledWith('/gamedays/');
    expect(
      JSON.parse(window.localStorage.getItem(RECENT_KEY) || '[]')
    ).toEqual([{ id: 'page-1', label: 'Übersicht', url: '/gamedays/', lang: 'de' }]);

    fireEvent.click(combobox());
    fireEvent.click(screen.getAllByRole('option')[2]);
    fireEvent.click(combobox());
    fireEvent.click(screen.getAllByRole('option')[3]);
    expect(
      JSON.parse(window.localStorage.getItem(RECENT_KEY) || '[]').map(
        (entry: { id: string }) => entry.id
      )
    ).toEqual(['gameday-1', 'team-1', 'page-1']);
  });

  it('remembers club results like pages and teams', async () => {
    const search = deferred<NavSearchResponse>();
    fetchMock.mockReturnValue(search.promise);
    renderWidget();
    await typeQuery('munich spatzen');
    await advance(150);
    await resolveSearch(
      search,
      response([
        group('entities', 'Spieltage & Teams', [
          item({
            id: 'club-7',
            kind: 'club',
            label: 'Munich Spatzen e.V.',
            sublabel: 'Club',
            url: '/club/munich-spatzen/',
          }),
        ]),
      ])
    );

    fireEvent.click(screen.getByRole('option'));
    expect(navigate).toHaveBeenCalledWith('/club/munich-spatzen/');
    expect(
      JSON.parse(window.localStorage.getItem(RECENT_KEY) || '[]')
    ).toEqual([
      {
        id: 'club-7',
        label: 'Munich Spatzen e.V.',
        url: '/club/munich-spatzen/',
        lang: 'de',
      },
    ]);
  });

  it('records internal navigation links and ignores external/empty/non-HTML ones', async () => {
    renderWidget();
    const clickLink = (href: string, text: string) => {
      const anchor = document.createElement('a');
      anchor.setAttribute('href', href);
      anchor.textContent = text;
      anchor.addEventListener('click', (event) => event.preventDefault());
      document.body.appendChild(anchor);
      fireEvent.click(anchor);
    };

    clickLink('/gamedays/', 'Spieltage');
    expect(
      JSON.parse(window.localStorage.getItem(RECENT_KEY) || '[]')
    ).toEqual([
      {
        id: 'link-/gamedays/',
        label: 'Spieltage',
        url: '/gamedays/',
        lang: 'de',
      },
    ]);

    clickLink('https://example.test/', 'Extern');
    clickLink('//example.test/x', 'Protokollrelativ');
    clickLink('', 'Leer');
    clickLink('/ohne-text/', '   ');
    const emptyAnchor = document.createElement('a');
    emptyAnchor.setAttribute('href', '/leerer-text/');
    emptyAnchor.addEventListener('click', (event) => event.preventDefault());
    document.body.appendChild(emptyAnchor);
    fireEvent.click(emptyAnchor);
    expect(
      JSON.parse(window.localStorage.getItem(RECENT_KEY) || '[]')
    ).toHaveLength(1);

    const svgAnchor = document.createElementNS(
      'http://www.w3.org/2000/svg',
      'a'
    );
    svgAnchor.setAttribute('href', '/svg/');
    svgAnchor.textContent = 'SVG';
    document.body.appendChild(svgAnchor);
    fireEvent.click(svgAnchor);

    const div = document.createElement('div');
    document.body.appendChild(div);
    fireEvent.click(div);
    fireEvent.click(document);
    expect(
      JSON.parse(window.localStorage.getItem(RECENT_KEY) || '[]')
    ).toHaveLength(1);
  });

  it('offers only pages of this language and never the current page', () => {
    document.documentElement.lang = 'en';
    window.history.replaceState(null, '', '/venues/map/');
    window.localStorage.setItem(
      RECENT_KEY,
      JSON.stringify([
        { id: 'map', label: 'Club map', url: '/venues/map/', lang: 'en' },
        { id: 'teams', label: 'Teams', url: '/teammanager/', lang: 'en' },
        { id: 'help', label: 'Hilfe', url: '/help/', lang: 'de' },
        { id: 'old', label: 'Sign in', url: '/login/' },
      ])
    );
    renderWidget();
    const click = (html: string) => {
      const box = document.createElement('div');
      box.innerHTML = html;
      document.body.appendChild(box);
      box.addEventListener('click', (event) => event.preventDefault());
      fireEvent.click(box.querySelector('a')!);
    };
    click('<a href="/gamedays/"><i></i>\n  All\n  gamedays </a>');
    click('<a href="/help/" target="_blank">Help</a>');
    click('<a data-no-recent href="/help/">Help</a>');

    fireEvent.focus(combobox());
    expect(
      screen.getAllByRole('option').map((option) => option.textContent)
    ).toEqual(['All gamedays', 'Teams']);

    // The language of the entry is the page's at the time of the visit.
    expect(
      JSON.parse(window.localStorage.getItem(RECENT_KEY) || '[]')[0]
    ).toEqual({
      id: 'link-/gamedays/',
      label: 'All gamedays',
      url: '/gamedays/',
      lang: 'en',
    });
  });

  it('focuses the search on Ctrl+K, Cmd+K and "/" and ignores typing elsewhere', async () => {
    renderWidget();
    fireEvent.change(combobox(), { target: { value: 'abc' } });
    await flushMicrotasks();

    fireEvent.keyDown(document, { key: 'k', ctrlKey: true });
    expect(document.activeElement).toBe(combobox());
    expect(combobox().selectionStart).toBe(0);
    expect(combobox().selectionEnd).toBe(3);

    combobox().blur();
    fireEvent.keyDown(document, { key: 'K', metaKey: true });
    expect(document.activeElement).toBe(combobox());

    combobox().blur();
    fireEvent.keyDown(document, { key: '/' });
    expect(document.activeElement).toBe(combobox());

    combobox().blur();
    fireEvent.keyDown(document, { key: 'k', ctrlKey: true, altKey: true });
    expect(document.activeElement).not.toBe(combobox());
    fireEvent.keyDown(document, { key: 'x', ctrlKey: true });
    expect(document.activeElement).not.toBe(combobox());
    fireEvent.keyDown(document, { key: 'k' });
    expect(document.activeElement).not.toBe(combobox());
    fireEvent.keyDown(document, { key: '/', ctrlKey: true });
    fireEvent.keyDown(document, { key: '/', metaKey: true });
    fireEvent.keyDown(document, { key: '/', altKey: true });
    expect(document.activeElement).not.toBe(combobox());

    const externalInput = document.createElement('input');
    const externalTextarea = document.createElement('textarea');
    const editableDiv = document.createElement('div');
    editableDiv.setAttribute('contenteditable', 'true');
    const plainDiv = document.createElement('div');
    document.body.append(
      externalInput,
      externalTextarea,
      editableDiv,
      plainDiv
    );
    fireEvent.keyDown(externalInput, { key: 'k', ctrlKey: true });
    expect(document.activeElement).not.toBe(combobox());
    fireEvent.keyDown(externalTextarea, { key: '/', metaKey: false });
    expect(document.activeElement).not.toBe(combobox());

    Object.defineProperty(editableDiv, 'isContentEditable', {
      configurable: true,
      value: true,
    });
    fireEvent.keyDown(editableDiv, { key: 'k', metaKey: true });
    expect(document.activeElement).not.toBe(combobox());

    fireEvent.keyDown(plainDiv, { key: 'k', ctrlKey: true });
    expect(document.activeElement).toBe(combobox());

    externalInput.focus();
    fireEvent.keyDown(externalInput, { key: 'k', ctrlKey: true });
    expect(document.activeElement).toBe(externalInput);
  });

  it('uses default debounce, storage, navigate and POST defaults', async () => {
    const assign = vi.fn();
    const originalLocation = window.location;
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: { ...originalLocation, assign },
    });
    const submit = vi
      .spyOn(HTMLFormElement.prototype, 'submit')
      .mockImplementation(() => {});
    const search = deferred<NavSearchResponse>();
    fetchMock.mockReturnValue(search.promise);

    render(
      <I18nextProvider i18n={i18n}>
        <Omnisearch endpoint="/custom/search/" />
      </I18nextProvider>
    );
    await typeQuery('default');
    await advance(150);
    expect(fetchMock.mock.calls[0][0]).toBe('/custom/search/');
    await resolveSearch(
      search,
      response([
        group('pages', 'Seiten', [
          item({ id: 'page-default', kind: 'page', label: 'Seite', url: '/seite/' }),
        ]),
        group('account', 'Konto', [
          item({
            id: 'logout-default',
            kind: 'account',
            label: 'Abmelden',
            url: '/logout/',
            method: 'post',
          }),
        ]),
      ])
    );
    fireEvent.click(screen.getAllByRole('option')[0]);
    expect(assign).toHaveBeenCalledWith('/seite/');
    expect(
      JSON.parse(window.localStorage.getItem(RECENT_KEY) || '[]')
    ).toEqual([{ id: 'page-default', label: 'Seite', url: '/seite/', lang: 'de' }]);

    fireEvent.change(combobox(), { target: { value: 'logout' } });
    await flushMicrotasks();
    const logoutSearch = deferred<NavSearchResponse>();
    fetchMock.mockReturnValue(logoutSearch.promise);
    await advance(150);
    await resolveSearch(
      logoutSearch,
      response([
        group('account', 'Konto', [
          item({
            id: 'logout-default',
            kind: 'account',
            label: 'Abmelden',
            url: '/logout/',
            method: 'post',
          }),
        ]),
      ])
    );
    fireEvent.click(screen.getByRole('option'));
    expect(submit).toHaveBeenCalledTimes(1);

    Object.defineProperty(window, 'location', {
      configurable: true,
      value: originalLocation,
    });
  });
});

describe('Omnisearch search=1 handoff', () => {
  it('focuses the input and opens the panel on desktop, stripping search=1', () => {
    window.localStorage.setItem(
      RECENT_KEY,
      JSON.stringify([{ id: 'recent-1', label: 'Alte Seite', url: '/old/', lang: 'de' }])
    );
    window.history.replaceState(
      { keep: true },
      '',
      '/gamedays/?search=1&league=west#top'
    );
    const replaceSpy = vi.spyOn(window.history, 'replaceState');
    mockViewport(false);

    renderWidget();

    expect(combobox()).toHaveFocus();
    expect(combobox()).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText('Zuletzt besucht')).toBeInTheDocument();
    expect(replaceSpy).toHaveBeenCalledWith(
      { keep: true },
      '',
      '/gamedays/?league=west#top'
    );
    expect(window.location.search).toBe('?league=west');
    expect(window.location.hash).toBe('#top');
  });

  it('opens on desktop when search=1 is the only query parameter', () => {
    window.history.replaceState(null, '', '/?search=1');
    const replaceSpy = vi.spyOn(window.history, 'replaceState');
    mockViewport(false);

    renderWidget();

    expect(replaceSpy).toHaveBeenCalledWith(null, '', '/');
    expect(combobox()).toHaveFocus();
    expect(window.location.search).toBe('');
  });

  it('clicks the mobile search trigger below 1200px and strips search=1', () => {
    window.history.replaceState(null, '', '/gamedays/?search=1&league=west');
    const replaceSpy = vi.spyOn(window.history, 'replaceState');
    mockViewport(true);
    const bar = document.createElement('div');
    bar.className = 'ls-bar--mobile';
    const trigger = document.createElement('button');
    trigger.setAttribute('data-search-trigger', '');
    const onClick = vi.fn();
    trigger.addEventListener('click', onClick);
    bar.appendChild(trigger);
    document.body.appendChild(bar);

    renderWidget();

    expect(onClick).toHaveBeenCalledTimes(1);
    expect(replaceSpy).toHaveBeenCalledWith(null, '', '/gamedays/?league=west');
    expect(window.location.search).toBe('?league=west');
  });

  it('still strips search=1 on mobile when the header trigger is absent', () => {
    window.history.replaceState(null, '', '/?search=1');
    const replaceSpy = vi.spyOn(window.history, 'replaceState');
    mockViewport(true);

    renderWidget();

    expect(replaceSpy).toHaveBeenCalledWith(null, '', '/');
    expect(window.location.search).toBe('');
  });

  it('leaves the URL alone when search=1 is absent', () => {
    window.history.replaceState(null, '', '/gamedays/?foo=1');
    const replaceSpy = vi.spyOn(window.history, 'replaceState');
    mockViewport(false);

    renderWidget();

    expect(replaceSpy).not.toHaveBeenCalled();
    expect(window.location.search).toBe('?foo=1');
    expect(combobox()).toHaveAttribute('aria-expanded', 'false');
  });
});
