import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useTranslation } from "react-i18next";

import { searchOfficials } from "../api/people";
import type { TeamOfficial } from "../api/types";

/** The stored crew slot: a linked directory person or a free-text name. */
export interface PersonValue {
  official: number | null;
  name: string | null;
}

/**
 * What a custom closed-state trigger needs to draw itself. The trigger owns the
 * button; the picker only says which state it is in and hands over the toggle.
 */
export interface PickTriggerState {
  open: boolean;
  /** The stored name, or "Offiziellen wählen" while the slot is empty. */
  displayName: string;
  /** Linked to a directory person (as opposed to free text or empty). */
  linked: boolean;
  /** Neither a link nor a name. */
  empty: boolean;
  disabled: boolean;
  toggle: () => void;
}

interface PersonPickerProps {
  /** Role label ("Schiedsrichter"); every accessible name starts with it. */
  label: string;
  value: PersonValue;
  /** Officials team pk — its people sort to the top, nothing is filtered out. */
  teamId: number | null;
  /** The game the crew is for: the server decides the search on it. */
  gameId?: number | null;
  /** Linked elsewhere already: shown, but never offered. */
  taken?: Set<number>;
  disabled?: boolean;
  /** Injected in tests; the default asks the API. */
  search?: (query: string) => Promise<TeamOfficial[]>;
  onPick: (person: TeamOfficial) => void;
  onFreeText: (name: string) => void;
  /** Clears the slot back to "nobody". Omitted → no clear action is shown. */
  onClear?: () => void;
  /**
   * Custom closed-state trigger (a whole crew card row, say). The picker logic
   * — search, free text, focus and keyboard handling — stays the same; only the
   * button that opens it moves into the caller.
   */
  trigger?: (state: PickTriggerState) => ReactNode;
}

const MIN_QUERY_LENGTH = 2;
const DEBOUNCE_MS = 250;

/**
 * The last finished request. "Searching" is derived from it (any query without
 * a matching result is still in flight), so the effect never sets state
 * synchronously — that would cascade a render for every keystroke.
 */
type SearchResult =
  | { kind: "done"; term: string; people: TeamOfficial[] }
  | { kind: "offline"; term: string };

/** Exactly one first and one last name: what a free-text crew entry needs. */
export function isFullName(query: string): boolean {
  const tokens = query.trim().split(/\s+/).filter(Boolean);
  return tokens.length >= 2;
}

export function personName(person: TeamOfficial): string {
  return `${person.first_name} ${person.last_name}`.trim();
}

/**
 * Crew slot picker: a searchable replacement for the old team-only select.
 *
 * The operator types, the picker suggests people from the whole directory and
 * marks each option with its team. A person already linked to another slot is
 * shown but cannot be picked — the backend upserts by position and a double
 * booking is a data problem, not a preference.
 *
 * Free text stays possible, because a guest official may not be in the
 * directory at all. It needs a first and a last name (the point of the exercise
 * is a record somebody can be matched against later) and it is refused while a
 * person matches: offering the unlinked variant next to a found person is how
 * the old app produced records nobody could resolve.
 */
export default function PersonPicker({
  label,
  value,
  teamId,
  gameId = null,
  taken,
  disabled = false,
  search,
  onPick,
  onFreeText,
  onClear,
  trigger,
}: PersonPickerProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [result, setResult] = useState<SearchResult | null>(null);
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const optionId = useId();

  const runSearch = useMemo(
    () =>
      search ??
      ((term: string) => searchOfficials(term, teamId, undefined, gameId)),
    [search, teamId, gameId],
  );
  const blocked = taken ?? new Set<number>();

  const term = query.trim();
  const tooShort = term.length < MIN_QUERY_LENGTH;

  useEffect(() => {
    if (!open || tooShort) {
      return;
    }
    let alive = true;
    const timer = setTimeout(() => {
      runSearch(term)
        .then((people) => {
          if (!alive) {
            return;
          }
          setResult({ kind: "done", term, people });
          setActive(0);
        })
        .catch(() => {
          if (alive) {
            setResult({ kind: "offline", term });
          }
        });
    }, DEBOUNCE_MS);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [open, tooShort, term, runSearch]);

  useEffect(() => {
    if (open) {
      inputRef.current?.focus();
    }
  }, [open]);

  // A result only describes the query it was fetched for; anything else is
  // still "searching", without an extra state write.
  const settled = result !== null && result.term === term ? result : null;
  const people = settled?.kind === "done" ? settled.people : [];
  const hasResults = people.length > 0;
  const canFreeText = isFullName(query);
  const displayName =
    value.name?.trim() || t("ui:person.chooseOfficial");
  const linked = value.official !== null;
  const empty =
    value.official === null && (value.name ?? "").trim() === "";

  const close = (): void => {
    setOpen(false);
    setQuery("");
    setResult(null);
  };

  const toggle = (): void => {
    if (open) {
      close();
    } else {
      setOpen(true);
    }
  };

  const pick = (person: TeamOfficial): void => {
    if (blocked.has(person.id)) {
      return;
    }
    onPick(person);
    close();
  };

  const move = (step: number): void => {
    if (people.length === 0) {
      return;
    }
    let next = active;
    for (let hops = 0; hops < people.length; hops += 1) {
      next = (next + step + people.length) % people.length;
      if (!blocked.has(people[next].id)) {
        setActive(next);
        return;
      }
    }
  };

  const applyFreeText = (): void => {
    onFreeText(query.trim());
    close();
  };

  let note: string | null = null;
  if (tooShort) {
    note = t("ui:person.minChars", { count: MIN_QUERY_LENGTH });
  } else if (settled === null) {
    note = t("ui:person.searching");
  } else if (settled.kind === "offline") {
    note = t("ui:person.onlineOnly");
  } else if (settled.people.length === 0) {
    note = t("ui:person.noMatch");
  }

  return (
    <div className="pp">
      {trigger === undefined ? (
        <button
          aria-expanded={open}
          aria-haspopup="listbox"
          aria-label={t("ui:person.chooseOfficialFor", { label })}
          className="offsel ppbtn"
          disabled={disabled}
          onClick={toggle}
          type="button"
        >
          <span className="ppname">{displayName}</span>
          <span
            className={`pplink ${linked ? "pplink-on" : "pplink-free"}`}
          >
            {linked ? t("ui:person.linked") : t("ui:person.freeText")}
          </span>
        </button>
      ) : (
        trigger({
          open,
          displayName,
          linked,
          empty,
          disabled,
          toggle,
        })
      )}

      {open ? (
        <div className="pppanel">
          <input
            aria-activedescendant={
              hasResults ? `${optionId}-${active}` : undefined
            }
            aria-autocomplete="list"
            aria-controls={`${optionId}-list`}
            aria-label={t("ui:person.searchFor", { label })}
            autoComplete="off"
            className="sheetinput ppinput"
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "ArrowDown") {
                event.preventDefault();
                move(1);
              } else if (event.key === "ArrowUp") {
                event.preventDefault();
                move(-1);
              } else if (event.key === "Enter") {
                const person = people[active];
                if (person !== undefined) {
                  event.preventDefault();
                  pick(person);
                }
              } else if (event.key === "Escape") {
                event.preventDefault();
                close();
              }
            }}
            placeholder={t("ui:person.searchPlaceholder")}
            ref={inputRef}
            role="combobox"
            spellCheck={false}
            type="search"
            value={query}
          />

          {note === null ? null : (
            <p className="ppnote" role="status">
              {note}
            </p>
          )}

          <ul
            aria-label={t("ui:person.suggestions", { label })}
            className="pplist"
            id={`${optionId}-list`}
            role="listbox"
          >
            {people.map((person, index) => {
              const busy = blocked.has(person.id);
              return (
                <li
                  aria-disabled={busy || undefined}
                  aria-selected={index === active}
                  className={[
                    "ppoption",
                    busy ? "ppoption-busy" : null,
                    index === active && !busy ? "sel" : null,
                  ]
                    .filter(Boolean)
                    .join(" ")}
                  id={`${optionId}-${index}`}
                  key={person.id}
                  onClick={() => pick(person)}
                  role="option"
                >
                  <span className="ppperson">{personName(person)}</span>
                  <span className="ppteam">{person.team}</span>
                  {busy ? (
                    <span className="ppbusy">
                      {t("ui:person.alreadySet")}
                    </span>
                  ) : null}
                </li>
              );
            })}
          </ul>

          {onClear !== undefined &&
          (value.official !== null || (value.name ?? "").trim() !== "") ? (
            <button
              className="ppclear"
              onClick={() => {
                onClear();
                close();
              }}
              type="button"
            >
              {t("ui:person.clear")}
            </button>
          ) : null}

          {hasResults ? (
            <p className="ppnote">{t("ui:person.matchHint")}</p>
          ) : (
            <>
              <button
                className="ppfree"
                disabled={!canFreeText}
                onClick={applyFreeText}
                type="button"
              >
                {t("ui:person.useFreeText")}
              </button>
              {canFreeText ? null : (
                <p className="ppnote">{t("ui:person.freeTextHint")}</p>
              )}
            </>
          )}
        </div>
      ) : null}
    </div>
  );
}
