import {
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  useSyncExternalStore,
} from 'react';
import type { KeyboardEvent as ReactKeyboardEvent } from 'react';
import { useTranslation } from 'react-i18next';
import type { Fetcher } from 'ls-client';

import { fetchNavSearch } from './api';
import type { NavSearchGroup, NavSearchItem } from './api';
import { submitPostForm } from './csrf';
import { normalizeLanguage } from './i18n/config';
import {
  cleanRecent,
  clearRecent,
  isLogoutUrl,
  isRecentLink,
  rememberRecent,
  visibleRecent,
} from './recent';
import type { RecentItem } from './recent';

export const DEFAULT_DEBOUNCE_MS = 150;

/** No arrow key pressed yet: a query preselects its first hit, recents nothing. */
const NO_CHOICE = -1;

export interface OmnisearchProps {
  endpoint: string;
  debounceMs?: number;
  fetcher?: Fetcher;
  navigate?: (url: string) => void;
  submitPost?: (url: string) => void;
  storage?: Storage | null;
}

type DisplayGroup = Pick<NavSearchGroup, 'items'> & {
  key: string;
  label: string;
};

type SearchStatus = 'idle' | 'loading' | 'done' | 'error';

interface SearchState {
  status: SearchStatus;
  query: string;
  groups: NavSearchGroup[];
  total: number;
}

const IDLE_SEARCH: SearchState = {
  status: 'idle',
  query: '',
  groups: [],
  total: 0,
};

function defaultNavigate(url: string): void {
  window.location.assign(url);
}

/** The header's phone/tablet layout, where the field shares its row with Abbrechen. */
const MOBILE_QUERY = '(max-width: 1199.98px)';

function isMobile(): boolean {
  return window.matchMedia(MOBILE_QUERY).matches;
}

function onMobileChange(listener: () => void): () => void {
  const query = window.matchMedia(MOBILE_QUERY);
  query.addEventListener('change', listener);
  return () => query.removeEventListener('change', listener);
}

function pageLanguage() {
  return normalizeLanguage(document.documentElement.lang);
}

function isRecordable(item: NavSearchItem): boolean {
  // POST already returned in selectItem; pages and search entities are pages
  // the user visited, quick actions and account entries are not recents.
  return (
    item.kind === 'page' ||
    item.kind === 'club' ||
    item.kind === 'team' ||
    item.kind === 'gameday'
  );
}

export function Omnisearch({
  endpoint,
  debounceMs = DEFAULT_DEBOUNCE_MS,
  fetcher,
  navigate = defaultNavigate,
  submitPost = submitPostForm,
  storage,
}: OmnisearchProps) {
  const { t } = useTranslation();
  const mobile = useSyncExternalStore(onMobileChange, isMobile);
  const inputRef = useRef<HTMLInputElement>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const requestSeq = useRef(0);
  const uid = useId().replace(/[^A-Za-z0-9_-]/g, '');
  const listboxId = `ls-omni-listbox-${uid}`;

  const [query, setQuery] = useState('');
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(NO_CHOICE);
  const [search, setSearch] = useState<SearchState>(IDLE_SEARCH);
  const [recents, setRecents] = useState<RecentItem[]>(() =>
    cleanRecent(storage)
  );

  const trimmed = query.trim();

  const closePanel = useCallback((): void => {
    setOpen(false);
    setActiveIndex(NO_CHOICE);
  }, []);

  const forgetRecents = useCallback((): void => {
    setRecents(clearRecent(storage));
    closePanel();
  }, [closePanel, storage]);

  useEffect(() => {
    if (activeIndex !== NO_CHOICE) {
      rootRef
        .current!.querySelector('[aria-selected="true"]')!
        .scrollIntoView({ block: 'nearest' });
    }
  }, [activeIndex]);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get('search') !== '1') {
      return;
    }
    params.delete('search');
    const query = params.toString();
    const nextUrl = `${window.location.pathname}${
      query ? `?${query}` : ''
    }${window.location.hash}`;
    window.history.replaceState(window.history.state, '', nextUrl);
    if (isMobile()) {
      const trigger = document.querySelector<HTMLElement>(
        '.ls-bar--mobile [data-search-trigger]'
      );
      if (trigger) {
        trigger.click();
      }
      return;
    }
    inputRef.current!.focus();
    inputRef.current!.select();
  }, []);

  useEffect(() => {
    if (trimmed === '') {
      return undefined;
    }
    const sequence = requestSeq.current + 1;
    requestSeq.current = sequence;
    let controller: AbortController | null = null;
    const timer = window.setTimeout(() => {
      controller = new AbortController();
      setSearch({ status: 'loading', query: trimmed, groups: [], total: 0 });
      fetchNavSearch(endpoint, trimmed, {
        signal: controller.signal,
        fetcher,
      })
        .then((response) => {
          if (sequence !== requestSeq.current) {
            return;
          }
          if (!response || !Array.isArray(response.groups)) {
            throw new Error('invalid_response');
          }
          setSearch({
            status: 'done',
            query: trimmed,
            groups: response.groups.filter((group) => group.items.length > 0),
            total: response.total,
          });
        })
        .catch(() => {
          if (sequence !== requestSeq.current) {
            return;
          }
          setSearch({ status: 'error', query: trimmed, groups: [], total: 0 });
        });
    }, debounceMs);
    return () => {
      window.clearTimeout(timer);
      if (controller) {
        controller.abort();
      }
      requestSeq.current += 1;
    };
  }, [trimmed, endpoint, debounceMs, fetcher]);

  useEffect(() => {
    function handleDocumentClick(event: MouseEvent): void {
      const target = event.target;
      if (!(target instanceof Element)) {
        return;
      }
      const anchor = target.closest('a[href]');
      if (!(anchor instanceof HTMLAnchorElement)) {
        return;
      }
      const url = anchor.getAttribute('href')!;
      if (isLogoutUrl(url)) {
        forgetRecents();
        return;
      }
      if (!isRecentLink(anchor)) {
        return;
      }
      setRecents(
        rememberRecent(
          {
            id: `link-${url}`,
            label: anchor.textContent,
            url,
            lang: pageLanguage(),
          },
          storage
        )
      );
    }
    function handleSubmit(event: Event): void {
      const form = event.target;
      if (form instanceof HTMLFormElement && isLogoutUrl(form.action)) {
        forgetRecents();
      }
    }
    document.addEventListener('click', handleDocumentClick);
    document.addEventListener('submit', handleSubmit);
    return () => {
      document.removeEventListener('click', handleDocumentClick);
      document.removeEventListener('submit', handleSubmit);
    };
  }, [forgetRecents, storage]);

  useEffect(() => {
    function handlePointerDown(event: MouseEvent): void {
      if (!rootRef.current!.contains(event.target as Node)) {
        closePanel();
      }
    }
    document.addEventListener('mousedown', handlePointerDown);
    return () => document.removeEventListener('mousedown', handlePointerDown);
  }, [closePanel]);

  useEffect(() => {
    function handleDocumentKeyDown(event: KeyboardEvent): void {
      const target = event.target;
      const editable =
        target instanceof HTMLElement &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.isContentEditable);
      if (editable && target !== inputRef.current) {
        return;
      }
      const key = event.key.toLowerCase();
      const commandK =
        (event.ctrlKey || event.metaKey) && !event.altKey && key === 'k';
      const slash =
        event.key === '/' &&
        !event.ctrlKey &&
        !event.metaKey &&
        !event.altKey;
      if (!commandK && !slash) {
        return;
      }
      event.preventDefault();
      inputRef.current!.focus();
      inputRef.current!.select();
      setOpen(true);
    }
    document.addEventListener('keydown', handleDocumentKeyDown);
    return () =>
      document.removeEventListener('keydown', handleDocumentKeyDown);
  }, []);

  const status: SearchStatus =
    trimmed === ''
      ? 'idle'
      : search.query === trimmed
        ? search.status
        : 'loading';
  const offeredRecents = visibleRecent(
    recents,
    pageLanguage(),
    window.location.href
  );
  let groups: DisplayGroup[] = [];
  if (trimmed === '') {
    if (offeredRecents.length > 0) {
      groups = [
        {
          key: 'recent',
          label: t('ui:search.recent'),
          items: offeredRecents.map<NavSearchItem>((recent) => ({
            id: recent.id,
            kind: 'page',
            label: recent.label,
            sublabel: '',
            url: recent.url,
            method: 'get',
          })),
        },
      ];
    }
  } else if (status === 'done') {
    groups = search.groups;
  }

  const flatItems = groups.flatMap((group) => group.items);
  const sections = groups.map((group, groupIndex) => ({
    group,
    start: groups
      .slice(0, groupIndex)
      .reduce((sum, previous) => sum + previous.items.length, 0),
  }));
  const firstChoice = trimmed === '' ? NO_CHOICE : 0;
  const active = Math.min(
    activeIndex === NO_CHOICE ? firstChoice : activeIndex,
    flatItems.length - 1
  );
  const activeItem = active >= 0 ? flatItems[active] : null;
  const showPanel =
    open && (trimmed !== '' || offeredRecents.length > 0);
  const optionId = (index: number): string =>
    `${listboxId}-option-${index}`;

  function selectItem(item: NavSearchItem): void {
    closePanel();
    if (item.method === 'post') {
      if (isLogoutUrl(item.url)) {
        forgetRecents();
      }
      submitPost(item.url);
      return;
    }
    if (isRecordable(item)) {
      setRecents(
        rememberRecent(
          {
            id: item.id,
            label: item.label,
            url: item.url,
            lang: pageLanguage(),
          },
          storage
        )
      );
    }
    navigate(item.url);
  }

  function handleInputKeyDown(
    event: ReactKeyboardEvent<HTMLInputElement>
  ): void {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      if (flatItems.length === 0) {
        return;
      }
      event.preventDefault();
      setOpen(true);
      const last = flatItems.length - 1;
      // A closed panel shows no choice yet: the key opens it on the first/last.
      const from = showPanel ? active : NO_CHOICE;
      if (event.key === 'ArrowDown') {
        setActiveIndex(from === last ? 0 : from + 1);
      } else {
        setActiveIndex(from <= 0 ? last : from - 1);
      }
      return;
    }
    if (event.key === 'Enter') {
      if (!showPanel || !activeItem) {
        return;
      }
      event.preventDefault();
      selectItem(activeItem);
      return;
    }
    if (event.key === 'Escape') {
      // A type="search" input clears itself on Escape unless the default is
      // prevented; closing the panel must keep the typed query.
      event.preventDefault();
      closePanel();
    }
  }

  function handleCancel(): void {
    closePanel();
    const close = document.querySelector<HTMLElement>('[data-search-close]');
    if (close) {
      close.click();
    }
  }

  return (
    <div
      className="ls-omni"
      ref={rootRef}
      data-omnisearch-open={showPanel ? 'true' : 'false'}
    >
      <div className="ls-omni__field">
        <svg
          aria-hidden="true"
          className="ls-omni__icon"
          fill="none"
          focusable="false"
          height="18"
          stroke="currentColor"
          strokeLinecap="round"
          strokeWidth="2"
          viewBox="0 0 24 24"
          width="18"
        >
          <circle cx="11" cy="11" r="7" />
          <path d="m20 20-3.5-3.5" />
        </svg>
        <input
          aria-activedescendant={
            showPanel && activeItem ? optionId(active) : undefined
          }
          aria-autocomplete="list"
          aria-controls={listboxId}
          aria-expanded={showPanel}
          aria-haspopup="listbox"
          aria-label={t('ui:search.label')}
          autoComplete="off"
          className="ls-omni__input"
          name="q"
          onChange={(event) => {
            const value = event.target.value;
            setQuery(value);
            setActiveIndex(NO_CHOICE);
            setOpen(true);
            if (value.trim() === '') {
              setSearch(IDLE_SEARCH);
            }
          }}
          onClick={() => setOpen(true)}
          onFocus={() => setOpen(true)}
          onKeyDown={handleInputKeyDown}
          placeholder={
            mobile
              ? t('ui:search.placeholderShort')
              : t('ui:search.placeholder')
          }
          ref={inputRef}
          role="combobox"
          type="search"
          value={query}
        />
        <kbd aria-hidden="true" className="ls-omni__hint">
          {t('ui:search.hint')}
        </kbd>
        <button
          className="ls-omni__cancel"
          onClick={handleCancel}
          type="button"
        >
          {t('ui:search.cancel')}
        </button>
      </div>

      {showPanel ? (
        <div className="ls-omni__panel">
          {status === 'loading' ? (
            <p
              aria-live="polite"
              className="ls-omni__status ls-omni__status--loading"
              role="status"
            >
              {t('ui:search.loading')}
            </p>
          ) : null}
          {status === 'error' ? (
            <p className="ls-omni__status ls-omni__status--error" role="alert">
              {t('ui:search.error')}
            </p>
          ) : null}
          {status === 'done' && flatItems.length === 0 ? (
            <div className="ls-omni__empty" role="status">
              <p className="ls-omni__empty-title">
                {t('ui:search.noResults', { query: trimmed })}
              </p>
              <p className="ls-omni__empty-hint">
                {t('ui:search.noResultsHint')}
              </p>
            </div>
          ) : null}
          <div
            aria-label={t('ui:search.results')}
            className="ls-omni__list"
            id={listboxId}
            role="listbox"
          >
            {sections.map(({ group, start }) => {
              const labelId = `${listboxId}-group-${group.key}`;
              return (
                <div
                  aria-labelledby={labelId}
                  className="ls-omni__group"
                  key={group.key}
                  role="group"
                >
                  <div className="ls-omni__group-head">
                    <span className="ls-omni__chip" id={labelId}>
                      {group.label}
                    </span>
                  </div>
                  {group.items.map((item, itemIndex) => {
                    const index = start + itemIndex;
                    const selected = index === active;
                    return (
                      <div
                        aria-selected={selected}
                        className={
                          selected
                            ? 'ls-omni__option ls-omni__option--active'
                            : 'ls-omni__option'
                        }
                        id={optionId(index)}
                        key={item.id}
                        onClick={() => selectItem(item)}
                        onMouseDown={(event) => event.preventDefault()}
                        role="option"
                      >
                        <span className="ls-omni__option-label">
                          {item.label}
                        </span>
                        {item.sublabel ? (
                          <span className="ls-omni__option-sub">
                            {item.sublabel}
                          </span>
                        ) : null}
                      </div>
                    );
                  })}
                </div>
              );
            })}
          </div>
          {status === 'done' ? (
            <div className="ls-omni__footer">
              {t('ui:search.footer', { count: search.total })}
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

export default Omnisearch;
