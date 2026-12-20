# [0032] Internationalization strategy

## Status

**Accepted 2026-12-11.** Tracking issue: #2962. Catalog layout and key
conventions are superseded by [0033](0033-i18n-catalog-keys.md); this ADR remains
authoritative for language state, visibility gates, event labels and the
never-translate list.

## Context

LeagueSphere has a Django backend and independently built frontend applications. A
shared approach is needed to extract user-facing strings without changing German
runtime behavior, then introduce English only when a surface is complete. Django and
the frontend must use the same language choice for pages and API requests.

## Decision

### Languages and catalogs

German (`de`) is the source language; English (`en`) is the first translation target.
Existing German wording is wrapped verbatim during extraction. Copy-editing is a
separate step after extraction is complete.

The backend uses Django gettext and one project catalog under `locale/`, configured
through `LOCALE_PATHS = [BASE_DIR / "locale"]`. Each language has
`locale/<language>/LC_MESSAGES/django.po`, with compiled `django.mo` catalogs. Use
`gettext_lazy` (`_`) for text evaluated at import time (for example, model, form,
serializer, and choice declarations), and `gettext` for text evaluated while handling
a request (for example, view messages). Use `format_lazy()` when composing translated
fragments instead of formatting a lazy string eagerly (an f-string or `%` on a lazy
string evaluates it at import time). Django templates load `i18n` and use
`{% translate %}` or `{% blocktranslate %}`. Do not embed template translation tags in
inline JavaScript: pass translated values in a mapping serialized with Django's
`json_script` filter.

Frontends use the shared `packages/ls-i18n` package built on i18next. The standard
namespaces are `common`, `ui`, `domain`, `validation`, `modal`, and `error`. Keys are
semantic, nested camelCase names (for example, `button.addField`), rather than copies
of the translated text. German is the source catalog and the i18next fallback;
English is added as a target catalog. Each consuming app owns its catalogs under
`src/i18n/locales/<language>/<namespace>.json`.

Because `ls-i18n` is consumed as a sibling `file:` package, every Vite and Vitest
consumer must configure `resolve.dedupe` for `react`, `react-dom`, `i18next`,
`react-i18next`, and `i18next-browser-languagedetector`. This makes the package resolve
the app's installed peer copies instead of bundling duplicate React/i18n instances.

### Language state

The `django_language` cookie is the single source of truth shared by Django pages,
frontends, and API requests. Frontend language detection uses this order:

1. `django_language` cookie;
2. `localStorage` (a persisted fallback/cache);
3. the browser's navigator language.

The cookie has `Path=/` and `SameSite=Lax`, is `Secure` on HTTPS, and is readable by
JavaScript (not `HttpOnly`) so a frontend language change can update it. The frontend
also persists the selected language in local storage, updates the document's `lang`
attribute, and the shared `ls-client` sends the active language in `Accept-Language`.
Embedded contexts where cookies are unavailable may fall back to local storage and
the browser language.

### Visibility gates

Language work proceeds through three states:

1. **Extraction only:** wrap existing strings and create/update catalogs without
   changing runtime behavior.
2. **German-only runtime:** enable backend gettext/catalog wiring while keeping
   `LANGUAGES = [("de", "Deutsch")]`. Exercise English in tests, not as a public
   language option.
3. **English per completed surface:** expose English only when that surface's English
   catalog is complete and parity-checked, and its reachable backend strings are
   translated.

Until Phase 5, do not add language selectors to new apps, enable English publicly for
new surfaces, or change existing apps' language detection/selector behavior as part of
the extraction foundation. In particular, do not switch existing apps to cookie-first
precedence before Phase 5; preserve the designer's existing selector and the
designer/journey dashboard's current detection behavior until their planned migration.
A surface does not become English-enabled merely because gettext or its frontend
catalog has been wired.

### Enabled surfaces (Phase 5, 2026-12-19)

The Phase 5 gate is open (Chris approved implementing Task 5.1, #2983, ahead of the
RBAC freeze end). English is enabled per surface only where the catalogs pass parity.
The explicit list:

- **Backend (Django pages and API messages):** every app catalog, validated by
  `scripts/check_po_catalogs.py` (non-empty `de` and `en` msgstr, no fuzzy entries).
  `LANGUAGES = [("de", "Deutsch"), ("en", "English")]`; `LANGUAGE_CODE` stays `de`, so
  German remains the default and English is opt-in through the switcher or the cookie.
- **Frontend apps** (equal `de`/`en` leaf-key sets through
  `scripts/check_i18n_frontend.py`): `gameday_designer`, `help_chat`,
  `journey_dashboard`, `liveticker`, `passcheck`, `scorecard`, `scorecard_v2`,
  `share`.
- **Selector rendering:** the server-rendered header carries the Django switcher on
  every page (`league_manager/templates/includes/language_switcher.html`);
  `scorecard_v2` (account menu) and `passcheck` (navigation bar) render the shared
  `LanguageSelector`; `gameday_designer` keeps its existing selector. Embedded
  widgets (`share`, `help_chat`) and apps that run inside the Django chrome
  (`journey_dashboard`, `liveticker` v2) have no in-app selector, so a switch can
  never leave half a screen in the old language - they follow the cookie.

Detection is cookie-first on every surface: the `django_language` cookie wins over
`localStorage` and the browser language. An app whose catalogs fail parity is not
English-enabled: it keeps English out of the UI (pin `lng: 'de'`, the pre-5.1
`help_chat` pattern) until the parity check passes.

### Event labels

Translate an event's display label using its stable event `code` and generated code
list, with a translation key such as `event.<code>`. Use
`t('event.' + code, labelOf(code))` so the German vocabulary label is the default if a
translation is missing, rather than displaying the raw key. Task 4.0 adds the
`eventLabelKey(code)` helper for constructing this key. Check that each generated code
has labels in both language catalogs before enabling English. Keep event `wire` values
stable and untranslated; they are persisted and exchanged as machine values, not display
copy.

### Text that is never translated

Only user-visible copy is translated. Never translate log messages, exception class
names, database values, API field names, event wire names, URLs, or user-entered data
(such as team, league, and gameday names). These values are not catalog-managed UI
strings and must remain stable for diagnostics, persistence, integrations, and user
content.

## Consequences

- The shared backend catalog can create merge conflicts; catalog edits are serialized
  so one change at a time owns `locale/`.
- Extraction is intended to leave German output unchanged; language exposure is a
  separate, parity-gated change.
- Contributors use the procedures and commands in the
  [Internationalization section of the Contributor Guide](../../guides/contributor-guide.md#internationalization).
