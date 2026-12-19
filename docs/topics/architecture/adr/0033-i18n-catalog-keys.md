# [0033] Internationalization catalog keys

## Status

**Accepted 2026-12-13.** Supersedes the catalog layout and key conventions of
[0032](0032-i18n-strategy.md). 0032 remains authoritative for language state,
visibility gates, event labels and the never-translate list.

## Context

0032 established Django gettext with one project catalog under `locale/` and German
prose as the msgid ("wrap the existing German wording verbatim"). That works for the
first extraction, but it does not scale:

- Prose msgids are ambiguous: the same sentence in two contexts collapses into one
  catalog entry, so the two contexts cannot be translated or changed independently.
- A copy edit changes the msgid and orphans the translation.
- One shared catalog means every backend PR touches the same file, so catalog edits
  must be serialized across the whole project.
- The frontend already uses semantic nested keys (`button.addField`), so the two
  halves of the product would follow different conventions.

This ADR keeps 0032's language state, visibility gates, event-label strategy and
never-translate list, and replaces only the backend catalog and key conventions.

## Decision

### Key convention

Every backend translatable string gets a semantic key:

    <app>.<area>.<snake_case_name>

- `<app>` is the Django app label that owns the string (`league_manager`,
  `accounts`, `share`, `gamedays`, `officials`, `access`, `core`, ...). Code that
  belongs to the project rather than an app (settings, middleware, maintenance and
  error pages, the chat agent) uses `league_manager`.
- `<area>` is a stable feature, route or component grouping (`login`, `menu`,
  `maintenance`, `chat`, `db_error`, `detail`, ...).
- `<snake_case_name>` says what the string is, not what it says
  (`invalid_credentials`, not `wrong_password_or_user`).
- Lowercase ASCII, underscore-separated, no spaces and no numeric-suffix
  disambiguation (`button.save.2` is not a key - name the context instead).

Examples:

| Key | Where it is used |
|---|---|
| `accounts.login.invalid_credentials` | login form error |
| `share.menu.embed_widget` | share menu entry |
| `league_manager.maintenance.scope.off` | maintenance page scope switch |
| `league_manager.chat.path.bug.question.steps` | help chat bug path |
| `league_manager.chat.reply.queued` | help chat reply notice |
| `league_manager.db_error.title` | database error page title |

Frontend mapping: `packages/ls-i18n` keeps its own convention - nested camelCase
objects in per-namespace JSON files. Both sides use the same semantic path, in each
platform's syntax:

- the `<app>` segment is implicit on the frontend, because each app owns its
  catalogs under `src/i18n/locales/`;
- each remaining segment becomes a nested object level;
- `snake_case` becomes `camelCase`.

| Backend key | Frontend key |
|---|---|
| `accounts.login.invalid_credentials` | `login.invalidCredentials` |
| `share.menu.embed_widget` | `menu.embedWidget` |
| `gamedays.detail.team_saved` | `detail.teamSaved` |

Namespace selection (`common`, `ui`, `domain`, `validation`, `modal`, `error`) is
orthogonal and follows the existing frontend rules.

### Context lives in the key

Encode the context in the key path (`accounts.login.invalid_credentials`), not in a
gettext context. `pgettext`/`pgettext_lazy` is not the default mechanism; use it only
when a key genuinely cannot carry the context (for example a one-word generic label
that needs irreconcilably different translations), and leave a comment explaining
why. The same visible text in two contexts gets two keys.

### Python and templates

- `gettext_lazy` (`_`) for import-time text (models, forms, serializers, choices);
  `gettext` for request-time text (views, messages); `ngettext` for plurals.
- Templates use `{% translate "app.area.key" %}`.
- `blocktranslate` puts the key first, then the placeholders:

  ```django
  {% blocktranslate with name=team.name %}gamedays.detail.team_saved {{ name }}{% endblocktranslate %}
  ```

  produces `msgid "gamedays.detail.team_saved %(name)s"`.
- Plurals use `ngettext` or `blocktranslate count`, with `_one`/`_other` keys and
  catalog entries:

  ```django
  {% blocktranslate count counter=teams|length %}gamedays.detail.team_count_one{% plural %}gamedays.detail.team_count_other{% endblocktranslate %}
  ```

  The catalog gets `msgid "gamedays.detail.team_count_one"`,
  `msgid_plural "gamedays.detail.team_count_other"` and `msgstr[0]`/`msgstr[1]` for
  both languages.
- Inline JavaScript keeps 0032's rule: translated values are passed in a mapping
  serialized with `json_script`, never by embedding template tags in a script block.

### Catalog layout

- The root `locale/` stays and belongs to `league_manager`; `LOCALE_PATHS` is
  unchanged (`[BASE_DIR / "locale"]`).
- Every other app owns `<app>/locale/<language>/LC_MESSAGES/django.po` (Django
  discovers app locale directories through the app config).
- A msgid's app prefix must match the catalog that owns it: `gamedays.*` only in
  `gamedays/locale/...`, `league_manager.*` only in the root `locale/`.
- Compiled `.mo` catalogs are required next to every `.po` in development, test and
  production.

### de and en policy

- `de` is the text currently displayed: the msgstr is the exact wording the user
  sees today, even when that wording is English. Extraction preserves behaviour.
- `en` is the English translation.
- Every msgid needs a non-empty `de` and a non-empty `en` msgstr.
- No fuzzy entries except the file header.
- Named placeholders are identical in the msgid and in both msgstr values.

### .po hygiene

Catalogs are generated and updated only through `scripts/update_i18n_catalogs.py`:

    python3 scripts/update_i18n_catalogs.py --app <label>   # one catalog (league_manager -> root locale/)
    python3 scripts/update_i18n_catalogs.py --all           # every catalog
    python3 scripts/update_i18n_catalogs.py --all --existing --check --no-compile  # CI

The helper runs `makemessages --no-location`, normalizes `POT-Creation-Date`, removes
obsolete (`#~`) entries, and never overwrites existing msgstr values. `--check` fails
when a catalog is stale, still has obsolete entries or is not normalized. Do not run
`makemessages` by hand.

### Guardrails

- `scripts/check_po_catalogs.py` validates the committed catalogs:
  - no fuzzy entries (header excepted);
  - no empty `de` or `en` msgstr; a missing translation may only be excused through
    the shrink-only allowlist (entries may only be removed, never added, and every
    entry must still match a finding);
  - ownership: for dotted-key msgids the app prefix must match the owning catalog.
    German-prose msgids are legacy-valid and are not ownership-checked.
- `scripts/check_i18n_backend.py` stays msgid-agnostic: it verifies that user-facing
  strings are wrapped in gettext calls, not what a msgid looks like.
- `scripts/check_i18n_frontend.py` compares the `de` and `en` leaf-key sets of every
  frontend app with `src/i18n/locales` (the same comparison as
  `packages/ls-i18n`'s check-parity). Apps without catalogs are skipped.
- The JSX literal guard is piloted in `help_chat`: `no-restricted-syntax` on
  `JSXText` (because `eslint-plugin-react` does not support ESLint 10 yet). Other
  migrated apps have no such rule yet; brand names stay as constants or carry a
  reasoned suppression.
- `.mo` files are compiled in build/deploy (and in development setup) and shipped;
  `.po` alone is not enough.

### Serialization

One PR per catalog/app writes it at a time. This replaces 0032's "one PR owns
`locale/`": parallel PRs may touch different apps' catalogs, but two open PRs must
not edit the same catalog file.

### Migration

- Existing prose msgids stay valid. There is no big-bang rewrite.
- Each app converts its strings to keys when its extraction task rewrites it, and
  updates its own catalog then.
- New strings always use keys.

## Consequences

- Catalog conflicts shrink from one shared file to per-app files.
- Keys survive copy edits; changing German wording no longer orphans the
  translation.
- Reviewers read the `de` msgstr (the displayed text) instead of the msgid.
- Every app gains a `locale/` directory and a compiled catalog step.
- Contributors use the helper script instead of calling `makemessages` directly.
