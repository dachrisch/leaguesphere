# i18n String Extraction Plan - LeagueSphere

**Date:** 2026-12-11
**Status:** Revised after second-agent review (DeepAI sidecar, gpt-6-luna)

> **Revised 2026-12-13:** backend catalog and key guidance is superseded by
> [ADR 0033](../../architecture/adr/0033-i18n-catalog-keys.md). Strings use semantic keys
> (`<app>.<area>.<snake_case_name>`) and each app owns its catalog under
> `<app>/locale/`; the root `locale/` stays for `league_manager`. Where this plan wraps
> German prose or says "one project catalog", follow ADR 0033. Language state,
> visibility gates and frontend guidance stand.

**Goal:** Every user-facing string in LeagueSphere is extractable into a translation
catalog, with German as the source language and English as the first target, across the
Django backend and all frontend apps.

**Decisions already made with the user:**
- German source + English translation (no mass rewrite of German copy).
- Full stack, staged.
- Frontends share one i18n package (`packages/ls-i18n`) built on i18next.

## Status (2026-12-13)

- **P0 foundation merged** as `115658c75` (#3011): 0.1 inventory scanner, 0.2 gettext
  foundation, 0.3 `packages/ls-i18n`, 0.4 ADR 0032 + contributor guide.
- **Catalog redesign decided and merged** in stack #3041 as `eda4f5a10`: ADR 0033
  (dotted semantic keys `<app>.<area>.<snake_case>`, app-scoped catalogs with the root
  `locale/` kept for `league_manager`, `de` = current displayed text, `en` =
  translation, `.po` hygiene through `scripts/update_i18n_catalogs.py`, guards in
  `scripts/check_po_catalogs.py`). P1 #3039, P2 #3040, the 1.1 rework #3020 and 3.1
  #3022 all merged in that stack.
- **1.1 START NOW subset done:** `accounts`, `share` and `league_manager` backend
  extraction with semantic keys and app catalogs; `core`/`home`/`journey` remain
  parked for RBAC W5.
- **3.1 done:** `i18next-parser` config, key parity script, generated `eventKeys`.
- **Duplication analysis** (filtered inventory): 28.7% duplicate share (7,148
  candidates, 5,099 unique) versus 54.7% on the old noisy 18,302 set.
- **Next START NOW work** per the detailed plan: 2.1 (base/errors/shells except the 403
  template), 3.2 `journey_dashboard`, 3.3 `help_chat`, 5.2 translation completion; the
  1.1 remainder and the other WAIT tasks only after RBAC W5/W6 are merged.
- **RBAC snapshot caveat:** the concurrency table below is dated 2026-12-11; W5 is
  landing (R6-3 #3012 merged, #3004 matchreport still open) and W6 is not started -
  re-verify with the RBAC coordinator before starting a WAIT task.

---

## 1. Current state

**Verified in the checkout:**

| Area | State |
|---|---|
| Backend i18n | `USE_I18N = True`, `LANGUAGE_CODE = "de-de"` (`league_manager/settings/base.py:186`); no `LANGUAGES`, no `LocaleMiddleware`, no gettext calls, no project `locale/` or `.po`/`.mo` files |
| Django middleware | `SessionMiddleware` -> `CommonMiddleware`; `LocaleMiddleware` absent |
| Templates | `<html lang="de">` hardcoded in `league_manager/templates/base.html:18`; custom 403/404/500 templates; `scorecard_v2`, `share` widget and frontend shells have their own HTML with hardcoded language and German `<noscript>` text |
| Inline JS | Dozens of project templates contain `<script>` blocks (counts range 20-65 depending on inclusion of built shells; the inventory script will produce the authoritative number) |
| Frontend i18n | `gameday_designer` (402 `t()` uses) and `journey_dashboard` (17) already use i18next with `de`/`en` JSON catalogs and typed resources. The designer's `LanguageSelector` is **already rendered** in `AppHeader.tsx:96`. `journey_dashboard` detects `localStorage` then `navigator` |
| Frontends with no i18n | `passcheck`, `liveticker`, `scorecard`, `scorecard_v2`, `help_chat`, `share`, `packages/ls-client` |
| Shared vocabulary | `packages/ls-client/src/vocabulary.ts` exports `labelOf()`/`wireOf()`; Python vocabulary distinguishes stable `code`, persisted `wire`, display `label` |
| Formatting | `liveticker/src/v2/format.ts` hardcodes `de-DE` date/time formatting |
| Exports | `matchreport` produces CSV downloads and HTML reports - **no PDF output exists** |
| Email | No first-party email sending found; Django auth URLs have no password-reset route (verify before ruling emails out entirely) |
| Tooling | `msgfmt`/`xgettext` on the dev machine; gettext not installed in `container/app.Dockerfile` (multi-stage build) |

**Estimated, not verified** (label until the inventory script runs): ~48 `messages.*`,
~50+ `ValidationError`s, ~150 form `label`/`help_text`/`error_messages`, ~100 project
templates with user-facing copy, per-app frontend string counts.

---

## 2. Inventory and scope decision (new Phase 0 deliverable)

Before extraction starts, produce `scripts/i18n_inventory.py` output committed as
`docs/topics/guides/i18n-inventory.md`: every source of user-facing text with counts and
owner. It must cover:

- Python: `messages.*`, `ValidationError`, form labels/help texts/errors, model
  `verbose_name`/choices, admin, management commands, `HttpResponse` text, maintenance
  and DB-guard pages.
- Templates: text nodes, `title`, `aria-label`, `alt`, placeholders, button values,
  `data-*` strings, inline `<script>` strings, `<noscript>`.
- HTML shells: `scorecard_v2`, `share` widget, liveticker shell, frontend `index.html`,
  custom error pages, `db_error.html`.
- Frontends: JSX text, attributes, validation messages, modal copy, error strings.
- Exports/reports: CSV headers, report titles, explanatory text, filenames (keep
  machine-readable column names stable if contractual).
- Help content: `league_manager/templates/help/` (content, navigation, metadata).
- Event vocabulary: display labels by stable `code`.
- Formatting: dates, times, numbers, currency in Django and JS.

**Scope boundary to document:** catalog-managed static UI strings are in scope;
user-entered data (team/league/gameday names) is not. Staff-authored or
database-provided display text must be classified explicitly per field.

**Explicitly out of scope (documented, not silently skipped):** log messages, exception
class names, API field names, event `wire` names, developer docs, Django admin chrome,
sport rules JSON structure, browser/framework-provided strings, localized URLs and
`hreflang` (sitemaps stay as they are; revisit only if translated pages need indexing).

---

## 3. Conventions

**Backend (Django gettext)**
- `gettext_lazy` at import time (models, forms, serializers, choices); `gettext` at
  request time (views, messages).
- `format_lazy()` when composing translated fragments.
- Wrap existing German text as-is inside `_()` / `{% translate %}`. Never rewrite copy
  while extracting.
- Never translate: log messages, exception class names, DB values, API field names,
  event `wire` names, URLs.
- Templates: `{% load i18n %}`, `{% translate "..." %}`,
  `{% blocktranslate %}...{% endblocktranslate %}` (with `trimmed`, `count`).
- Inline JS gets a `json_script` translation map, not `{% translate %}` inside JS.
- **Catalog layout (decided):** one project catalog at `locale/`
  (`LOCALE_PATHS = [BASE_DIR / "locale"]`), `django.po` per language. Known cost: a large
  shared file and merge conflicts - mitigate by serializing catalog updates (one PR at a
  time owns `locale/`) and by not editing catalogs in parallel subagents.
- `.mo` files are compiled in CI/build and shipped in the image; gettext is a
  builder/CI dependency, not a runtime dependency. The production image test asserts
  the compiled catalogs are present.

**Frontend (i18next via `packages/ls-i18n`)**
- Namespaces: `common`, `ui`, `domain`, `validation`, `modal`, `error`.
- Nested semantic camelCase keys (`button.addField`); key ownership per app; duplicate
  strings are allowed until a shared `common` entry is clearly reused across apps.
- `de` is the source and fallback; `en` is the translation. Interpolation uses named
  placeholders; plurals use i18next `_one`/`_other` keys.
- Event labels: `t('event.' + code, labelOf(code))` with an **explicit generated list**
  of codes (from `gameevents/sport/*.json`) and a parity test that every code has a
  label in `de` and `en`. `wire` stays untranslated.
- Language selection (decided): the `django_language` cookie is the single source of
  truth across Django pages, SPAs and API calls. Frontend precedence is
  `django_language` cookie -> `localStorage` -> `navigator`; `chooseLanguage()` writes
  the cookie with `Path=/` and attributes consistent with Django's cookie settings
  (`SameSite=Lax`, `Secure` where the deployment sets it, not `HttpOnly` so JS can read
  it; localStorage stays a cache), updates `<html lang>`, and the same value is sent as
  `Accept-Language`. `LocaleMiddleware` already prefers that cookie, so both sides
  agree. Embedded third-party contexts (`share` widget) fall back to
  `navigator`/localStorage when cookies are unavailable. Keep each app's current
  behavior until Phase 5; changing precedence is a behavior change, not extraction.
- `<html lang>` kept in sync; `ls-client` sends `Accept-Language` via
  `setLanguageProvider()`; legacy Axios/fetch callers audited separately.
- `packages/ls-i18n` is a source package consumed via `file:` dependency like
  `ls-client`; `i18next`/`react-i18next` are peer dependencies with versions pinned to
  the existing apps; each app's `package-lock.json` is updated in the app PR.

---

## 4. Visibility rule: what can be built without users noticing

Extraction is output-neutral for `de` users, but the current app already exposes
language UI, and several changes would alter behavior. Define three states and gate each:

1. **Extraction only** - wrap strings, generate catalogs, no runtime change. Invisible.
2. **German-only runtime** - middleware/catalog wiring active but `LANGUAGES` restricted
   to `de`; English code paths exercised only in tests via `translation.override`.
   Invisible if `LANGUAGE_CODE` formatting is verified.
3. **English availability per surface** - only after that surface's catalog is complete
   and parity-checked.

Specific gates:
- **Do not change existing designer/journey detection or selector behavior** in the
  foundation PR. Their current English capability is already visible; preserve it.
- **Language switcher:** do not add it to any new app before Phase 5. The designer
  already has one; leave it as is.
- **`set_language`:** under `LANGUAGES = [de]` Django rejects `en`; test the
  unsupported-language behavior explicitly and test English rendering with a settings
  override, not through the public view.
- **`LANGUAGE_CODE` `de-de` -> `de`:** verify date/number/time formats and template
  output before accepting; revert to `de-de` if anything differs unexpectedly.
- **Completeness check:** a per-app script comparing `de` and `en` key sets must pass
  before `en` is exposed for that app.
- **Cookie/SPA consistency:** a test where `django_language=de` and `localStorage=en`
  disagree must prove the cookie wins for page rendering and API responses, and that a
  language switch in the SPA updates the cookie so both surfaces flip together. The
  cookie is written with `Path=/`; a switch made from a nested SPA route must be
  reflected on a Django page and on an API request. English is enabled for a connected
  surface only when the frontend key sets match **and** the backend strings reachable
  from it are translated.

With these gates, Phases 0-3 are a no-op for users and can start immediately.

---

## 4b. RBAC cross-conflict analysis (2026-12-11)

The multi-tenant RBAC program runs in this repo at the same time: 55 PRs in waves W0-W7
with strict per-lane file ownership
(`docs/topics/planning/current/2026-12-08-multi-tenant-rbac-agent-execution-plan.md`
§2-§3). As of 2026-12-11: **W0-W3 merged, W4 on its integration branch, W5-W7 not
started.**

Marks: **START NOW** = no RBAC-owned path; **COORDINATE** = append-only or one-line
shared file, rebase and inform the RBAC coordinator; **WAIT** = an RBAC lane owns the
path, start only after that wave merges.

| Area / task | RBAC owner, wave | Mark |
|---|---|---|
| 0.1 inventory script (`scripts/`, docs) | none | START NOW |
| 0.2 backend foundation (`settings/base.py`, `urls.py`, `locale/`, Dockerfile) | settings L2/L3 W1-W2 (merged), L16 W7 later; urls L3 W2 (merged) | START NOW, rebase before W7 |
| 0.2/0.3 `scope-mapping.txt` edits | append-only, any lane | COORDINATE |
| 0.3 `packages/ls-i18n` (new) | none | START NOW |
| 0.3 `ls-client/src/http.ts`, `index.ts` | `permissions.ts` L6 W3 / L12 W5 | COORDINATE (one-line export) |
| 0.4 ADR + guide | ADR directory coordinator-owned (Lane C); guides owned by RBAC coordinator | COORDINATE both |
| 1.1 `accounts`, `share` | none | START NOW |
| 1.1 `core` | L2 W5; L5 W4 (commands) | WAIT until W5 |
| 1.1 `home/service/`, `journey/views.py` | L11 W5 | WAIT until W5 |
| 1.1 home/journey templates | not owned | START NOW |
| 1.1 `league_manager` backend | L3 W2 merged; L16 W7 | START NOW, rebase before W7 |
| 1.2 `gamedays`, `gameevents` | L7 W4-W5, L8 W4 | WAIT until W5 |
| 1.3 `officials` | L9 W4-W5, L13 W5 | WAIT until W5 |
| 1.4 `passcheck`, `teammanager` | L10 W4-W6; roster D53 | WAIT until W6 **and** roster switch-over |
| 1.5 `access` models/actions/policy | L2 (W3 merged); L16 W7 | START NOW, rebase before W7 |
| 1.5 `access/management/commands` | L5 W4; `export_league.py` L15 W2 (merged) | WAIT until W4 merged for the rest; export START NOW |
| 1.5 `access/views`, urls, templates, service/requests | L12 W5; `switch.py` L6 W3 (merged) | WAIT until W5; `switch.py` START NOW |
| 1.5 `access/league_admin.py` | L13 W5 | WAIT until W5 |
| 1.5 `access/tests/isolation/` | L14 W6 | EXCLUDED from i18n scope |
| 1.5 `dbaccess/views.py`, `matchreport/` | L11 W5 | WAIT until W5 |
| 1.5 dbaccess templates | not owned | START NOW |
| 1.5 `league_table/admin.py` | L13 W5 | WAIT until W5 |
| 1.5 other `league_table` files | not owned | START NOW |
| 2.1 base, error pages, utils, partials | none (403 template: L12 W5) | START NOW except 403 (WAIT W5) |
| 2.1 `site_header.html` | L6 W3 then L12 W5 | WAIT until W5 |
| 2.x `gamedays` templates | L7 W4-W5 | WAIT until W5 |
| 2.x `officials` templates | not owned (signup: L1 W1 merged) | START NOW, COORDINATE tests |
| 2.x `passcheck`/`teammanager` templates | L10 W4-W6; roster | WAIT until W6 **and** roster switch-over |
| 2.x `matchreport` templates | L11 W5 | WAIT until W5 |
| 2.x `share`, `liveticker`, `league_manager` (non-header), `scorecard` v1 | none | START NOW |
| 3.1 tooling, 3.2 `journey_dashboard`, 3.3 `help_chat` | none | START NOW |
| 4.0 `ls-client/vocabulary.ts` | `permissions.ts` L12 W5 | COORDINATE |
| 4.1 `passcheck` | L10 W6; roster | WAIT until W6 **and** roster switch-over |
| 4.5 `scorecard_v2` | L8 W5, L10 W6 | WAIT until W6 |
| 4.2 `liveticker`, 4.3 `scorecard`, 4.4 `share` | none | START NOW |
| 4.6 `gameday_designer` | L11 W4-W5 | WAIT until W5 |
| 5.1 enable English (settings, header, selectors) | L16 W7 + merge freeze | WAIT until L16 W7 is merged **and** the freeze ends |
| 5.2 translations | none | START NOW |
| 5.3 stage QA | single stage slot shared with RBAC | COORDINATE |
| 6.1 CI (`scope-mapping.txt` is append-only) | any lane adding a path | COORDINATE |
| 6.2 docs (`AGENTS.md`, guides) | RBAC coordinator | COORDINATE |

**Rule while RBAC is active:** i18n work is limited to START NOW tasks. A WAIT task is
parked until its wave is **merged** (not merely started), and every COORDINATE change is
a one-line/append-only hunk rebased on the merged wave. The fully conflict-free starting
set is Phase 0 minus the ADR/guide/scope-map edits, Phase 3, and the
`liveticker`/`scorecard`/`share` frontend tasks.

**Boundaries.**
- Enabling English (5.1) waits for the end of the RBAC merge freeze - one gameday
  weekend after M3 - not just for the go-live.
- The roster feature (#2908, D51-D53) is a third concurrent stream owning passcheck and
  teammanager roster/transfer views; `passcheck`/`teammanager` waits must be agreed with
  both it and RBAC.
- i18n should be registered with the RBAC coordinator as a coordinated external
  workstream (exact file/PR list, handoffs, shared-file edits, rebase order, stage
  slot) before any COORDINATE or WAIT task starts; do not add it to the RBAC lane ledger
  without the coordinator's agreement.

**Staleness caveat:** this analysis was made on a checkout 50 commits behind
`origin/master` (release 6.13.0, later W3 merges, decisions D51-D54). Re-verify the wave
state against `origin/master` before executing; the RBAC docs on `origin/master` win.

---

## 5. Phases

### Phase 0 - Inventory + foundations (2-3 PRs)

- `scripts/i18n_inventory.py` + committed inventory doc (section 2).
- `league_manager/settings/base.py`: `LANGUAGE_CODE = "de"` (after format check),
  `LANGUAGES = [("de", "Deutsch")]`, `LOCALE_PATHS`, `LocaleMiddleware` after
  `SessionMiddleware` and before `CommonMiddleware`; `set_language` URL route.
- `locale/` stubs via `makemessages -l de -l en`.
- CI/build: gettext in the builder image; `compilemessages` in CI/build; image test that
  `.mo` files exist.
- `scripts/check_i18n_backend.py` (allowlist) + `scripts/tests/test_check_i18n_backend.py`.
- ADR `docs/topics/architecture/adr/00XX-i18n-strategy.md` (catalog layout, the
  `django_language`-cookie-as-source-of-truth decision, visibility gates, event-label
  strategy) + contributor-guide section.
- Tests: settings, middleware ordering, unsupported `set_language`, template rendering
  under `translation.override("en")`.
- Frontend PR: `packages/ls-i18n` (`createI18n`, `useTypedTranslation`, `testConfig`,
  `renderWithI18n`, `chooseLanguage`, `LanguageSelector` **not rendered anywhere new**),
  extraction tooling (`i18next-parser` config) from the start, `ls-client`
  `setLanguageProvider`; migrate `journey_dashboard` to the shared package without
  changing detection behavior; 100% package coverage.

### Phase 1 - Backend Python extraction (~5 PRs)

Batches: (1) `core`, `league_manager`, `accounts`, `home`, `share`, `journey`;
(2) `gamedays`, `gameevents`; (3) `officials`; (4) `passcheck`, `teammanager`;
(5) `access`, `dbaccess`, `league_table`, `matchreport` (CSV headers only, no PDF).

Per PR: wrap -> `makemessages -l de -l en` -> fill `en` -> `translation.override("en")`
tests -> `makemigrations --check` (lazy choices may add `AlterField` migrations; accept
deliberate ones, never change stored values) -> `black .` -> `pytest` -> commit `.po`.
Session messages: decide creation-vs-render translation and test a language change
across a redirect.

**Exit:** `check_i18n_backend.py` clean outside allowlist; `makemessages` no diff.

### Phase 2 - Backend templates (~5 PRs)

- `base.html`: `{% load i18n %}`, `lang="{{ LANGUAGE_CODE }}"`; no new switcher.
- Wrap ~100 templates ordered by size (`officials` 24, `league_manager` ~22,
  `gamedays` ~16, `dbaccess` 9, `teammanager` 9, `passcheck` 7, then the rest),
  including the shells, error pages and `<noscript>`.
- Inline script strings -> `json_script` maps.

**Exit:** no hardcoded German text nodes outside the allowlist; `makemessages` clean.

### Phase 3 - Frontend foundation + pilot (2-3 PRs)

- Finish `ls-i18n` (namespaces, extraction helper, missing-key test mode,
  key-parity checker).
- Pilot: `help_chat` fully extracted (selector not rendered).
- Finish `journey_dashboard` leftovers without changing detection.

**Exit:** two apps on the shared package; extraction and parity checks work; no visible
change.

### Phase 4 - Frontend rollout (one PR per app, split the two big ones)

Order: `passcheck` (3.6k) -> `liveticker` (5.2k) -> `scorecard` (6.8k) ->
`share` (widget/generator, embedded constraints) -> `scorecard_v2` (62.8k, sub-PRs by
screen area) -> `gameday_designer` (61.8k, migrate existing i18n, keep current selector).

Each app PR: locale JSON `de`/`en` -> replace literals with `t()` -> event labels via
`labelOf` fallback -> tests via `renderWithI18n` -> `npm run verify` -> key-parity
check. At the end of each app, enable `react/jsx-no-literals` **incrementally by migrated
directory** with an allowlist after a dry run.

### Phase 5 - Language UX, translations, QA (~1-2 PRs)

- Render the switcher in new apps; expose `en` per completed surface.
- English catalog review and German corrections.
- Stage QA both languages per app (`./container/deploy.sh stage`); screenshot review.
- In-app help topic for the language setting (`add-help-topic` skill).

### Phase 6 - Enforcement & maintenance (~1 PR)

- CI: stale-catalog check, extraction diff, key parity, `jsx-no-literals`.
- Update per-app `AGENTS.md` and the contributor guide.
- Weblate later - out of scope.

---

## 6. Testing strategy

- **Backend:** default test language stays `de` so existing German assertions pass. Add
  `translation.override("en")` tests for one message, one form error, one API
  `ValidationError`, one template per app. Test unsupported `set_language`, middleware
  ordering, session-message behavior across a redirect, compiled-catalog presence and
  `makemigrations --check`. `assertNumQueries` unaffected.
- **Frontend:** `testConfig` preserves each app's current test language (the designer
  and journey dashboard assert English today) and defaults new apps to `de` so existing
  German `getByText` queries stay valid; add tests for detection precedence,
  persistence, `<html lang>`, `Accept-Language` propagation (shared and legacy clients),
  key parity, plurals/interpolation, and a language switch across routes. Missing-key
  handler throws in tests only. E2E: `de` plus one `en` smoke path.

## 7. Risks / gotchas

- Django session messages are translated when created and rendered after redirect.
- Lazy `choices` labels create migrations; `makemigrations --check` per batch.
- `de-de` -> `de` may change formats; verify before accepting.
- German decimal comma: Python `format()` is not locale-aware; use
  `django.utils.formats` outside templates.
- `%`-formatting with translated strings needs named placeholders.
- The designer's 402 keys must be migrated, not re-extracted.
- Keep German copy byte-identical during extraction; only Phase 5 edits wording.
- Dynamic event keys are invisible to extractors; use the generated code list.
- Shared `locale/` catalog creates merge conflicts; serialize catalog edits.
- `share` is embedded on third-party sites; language preference must work without
  third-party storage.

## 8. Estimate (me + subagents)

Assumptions: 3-4 subagents in parallel, one PR-sized task each, CI as the gate, review at
phase boundaries, stage available for Phase 5.

| Phase | PR-sized units | Agent wall-clock |
|---|---|---|
| 0 - Inventory + foundation | 2-3 | 1-2 days |
| 1 - Backend Python | 5 | 2-4 days |
| 2 - Backend templates | 5 | 3-5 days |
| 3 - Shared package + pilot | 2-3 | 1-2 days |
| 4 - Frontend rollout | 25-35 | 8-15 days |
| 5 - Translations + QA | 1-2 | 2-4 days |
| 6 - Enforcement | 1 | 1 day |
| **Total** | **~42-55 PRs** | **17-32 agent-days** |

The day ranges sum to 17-32 agent-days; parallelism and review latency compress that to
roughly **3-6 weeks wall-clock** (optimistic 3, likely 5, pessimistic 8+). The 3-week
figure is a lower bound, not the baseline: the dominant costs are the inventory,
translation review, and integration/test-fixing across independently configured apps,
not the shared package. Re-estimate after the Phase 3 pilot with measured PR throughput.
The invisible track (Phases 0-3) is ~1-2 weeks and can start immediately.
