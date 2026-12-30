# i18n String Extraction - Detailed Implementation Plan

> **Status:** completed — archived 2026-12-30.

> **Execution note:** each task below is a PR-sized unit meant for one fresh
> subagent. Read the master plan (`2026-12-11-i18n-string-extraction.md`) first.
> Never run two subagents that edit `locale/` or `packages/ls-i18n` at the same time.

> **Revised 2026-12-13:** backend catalog and key guidance is superseded by
> [ADR 0033](../../architecture/adr/0033-i18n-catalog-keys.md). Strings use semantic keys
> (`<app>.<area>.<snake_case_name>`) and each app owns its catalog under
> `<app>/locale/`; the root `locale/` stays for `league_manager`. Where this plan wraps
> German prose or says "one project catalog", follow ADR 0033. Language state,
> visibility gates and frontend guidance stand.

> **Status (2026-12-13):** the master plan's
> [Status (2026-12-13)](2026-12-11-i18n-string-extraction.md#status-2026-12-13) section
> records what has merged (P0, the ADR 0033 catalog redesign, the 1.1 START NOW subset,
> 3.1), the duplication numbers and the next START NOW tasks. Read it before picking a
> task; the RBAC marks below are a 2026-12-11 snapshot.

**Goal:** every user-facing string in LeagueSphere is extractable into a translation
catalog (German source, English first target), across the Django backend and all
frontend apps.

**Architecture:** Django gettext with one project catalog at `locale/`; frontends share
`packages/ls-i18n` (i18next) with per-app `de`/`en` JSON namespaces; the
`django_language` cookie is the single language source of truth; English is exposed
per surface only after key parity.

**Tech stack:** Django 6.x, Python 3.14+, pytest; React 19, Vite, TypeScript/JavaScript,
i18next/react-i18next, Vitest, ESLint.

---

## How to execute

1. Tasks are ordered; dependencies are stated in each task.
2. Every task follows RED -> GREEN -> REFACTOR: the test step comes before the code.
3. Verify locally before committing:
   - Backend: `black . && pytest <paths>` (test DB via `./container/spinup_test_db.sh`
     if needed, `MYSQL_HOST` exported as in `AGENTS.md`).
   - Frontend: `npm --prefix <app> run test:coverage && npm --prefix <app> run eslint`
     (or `python3 scripts/verify_app.py --app <name>` where it exists).
4. Commit with a conventional message; do not batch unrelated apps into one commit.
5. If a check fails for a reason outside the task's scope, stop and report - never
   weaken a test to make it pass.

## RBAC concurrency marks (2026-12-11)

The multi-tenant RBAC program runs in this repo at the same time (55 PRs, waves W0-W7,
strict per-lane file ownership:
`docs/topics/planning/current/2026-12-08-multi-tenant-rbac-agent-execution-plan.md`
§2-§3). **W0-W3 are merged, W4 is on its integration branch, W5-W7 are not started.**

- **START NOW** - no RBAC-owned path; execute immediately.
- **COORDINATE** - append-only or one-line shared file; rebase and inform the RBAC
  coordinator.
- **WAIT** - an RBAC lane owns the path; start only after that wave merges.

| Task | RBAC owner, wave | Mark |
|---|---|---|
| 0.1 inventory | none | START NOW |
| 0.2 backend foundation | settings L2/L3 W1-W2 (merged), L16 W7; urls L3 W2 (merged) | START NOW, rebase before W7 |
| 0.2/0.3 `scope-mapping.txt` edits | append-only, any lane | COORDINATE |
| 0.3 `ls-i18n` (new package) | none | START NOW |
| 0.3 `ls-client/src/http.ts`, `index.ts` | `permissions.ts` L6 W3 / L12 W5 | COORDINATE (one-line export) |
| 0.4 ADR + guide | ADR directory coordinator-owned (Lane C); guides owned by RBAC coordinator | COORDINATE both |
| 1.1 `accounts`, `share` | none | START NOW |
| 1.1 `core` | L2 W5 (models/actions/policy/predicates); L5 W4 (management commands) | WAIT until W5 |
| 1.1 `home/service/`, `journey/views.py` | L11 W5 | WAIT until W5 |
| 1.1 home/journey templates | not owned | START NOW |
| 1.1 `league_manager` backend | L3 W2 merged; L16 W7 | START NOW, rebase before W7 |
| 1.2 `gamedays`, `gameevents` | L7 W4-W5, L8 W4 | WAIT until W5 |
| 1.3 `officials` | L9 W4-W5, L13 W5 | WAIT until W5 |
| 1.4 `passcheck`, `teammanager` | L10 W4-W6; roster D53 | WAIT until W6 **and** roster switch-over |
| 1.5 `access` models/actions/policy/predicates | L2 (W3 merged); L16 W7 | START NOW, rebase before W7 |
| 1.5 `access/management/commands/export_league.py` | L15 W2 (merged) | START NOW, rebase |
| 1.5 `access/management/commands` (other) | L5 W4 | WAIT until W4 merged |
| 1.5 `access/service/identity_matching.py` | L5 W4 | WAIT until W4 merged |
| 1.5 `access/views/switch.py` | L6 W3 (merged) | START NOW, rebase |
| 1.5 `access/views` (except switch.py), urls, templates, service/requests | L12 W5 | WAIT until W5 |
| 1.5 `access/league_admin.py` | L13 W5 | WAIT until W5 |
| 1.5 `access/tests/isolation/` | L14 W6 | EXCLUDED from i18n scope (no user-facing strings)
| 1.5 `dbaccess/views.py`, `matchreport/` | L11 W5 | WAIT until W5 |
| 1.5 dbaccess templates | not owned | START NOW |
| 1.5 `league_table/admin.py` | L13 W5 | WAIT until W5 |
| 1.5 other `league_table` files | not owned | START NOW |
| 2.1 base/errors/utils/partials | none (403 template: L12 W5) | START NOW except 403 (WAIT W5) |
| 2.1 `site_header.html` | L6 W3 then L12 W5 | WAIT until W5 |
| 2.x `gamedays` templates | L7 W4-W5 | WAIT until W5 |
| 2.x `officials` templates | not owned (signup: L1 W1 merged) | START NOW, COORDINATE tests |
| 2.x `passcheck`/`teammanager` templates | L10 W4-W6; roster | WAIT until W6 **and** roster switch-over |
| 2.x `matchreport` templates | L11 W5 | WAIT until W5 |
| 2.x `share`, `liveticker`, `league_manager` (non-header), `scorecard` v1 | none | START NOW |
| 3.1 tooling, 3.2 journey_dashboard, 3.3 help_chat | none | START NOW |
| 4.0 vocabulary | `permissions.ts` L12 W5 | COORDINATE |
| 4.1 `passcheck` | L10 W6; roster | WAIT until W6 **and** roster switch-over |
| 4.5 `scorecard_v2` | L8 W5, L10 W6 | WAIT until W6 |
| 4.2 `liveticker`, 4.3 `scorecard`, 4.4 `share` | none | START NOW |
| 4.6 `gameday_designer` | L11 W4-W5 | WAIT until W5 |
| 5.1 enable English | L16 W7 + merge freeze | WAIT until L16 W7 is merged **and** the freeze ends |
| 5.2 translations | none | START NOW |
| 5.3 stage QA | single stage slot | COORDINATE |
| 6.1 CI | append-only | COORDINATE |
| 6.2 docs | RBAC coordinator | COORDINATE |

While RBAC is active, execute only START NOW tasks; park WAIT tasks until their wave is
**merged** (not merely started) and keep every COORDINATE change to a one-line/append-only
hunk. Enabling English (5.1) additionally waits for the end of the RBAC merge freeze -
one gameday weekend after M3 - not just the go-live. The roster feature (#2908,
D51-D53) is a third concurrent stream owning passcheck/teammanager roster and transfer
views, so agree those waits with it as well. Register i18n with the RBAC coordinator as a
coordinated external workstream before starting any COORDINATE or WAIT task. This
analysis was made on a checkout 50 commits behind `origin/master`; re-verify the wave
state before execution, the RBAC docs on `origin/master` win.

## Global string rules (apply to every task)

- Translate user-visible text only: headings, labels, buttons, help text, errors shown
  to users, modal copy, empty states, titles, `aria-label`/`alt`/placeholders.
- Do **not** translate: log messages, exception class names, DB values, API field
  names, event `wire` values, URLs, CSS classes, test fixtures, developer comments.
- Wrap the existing German text verbatim. Do not improve wording while extracting.
- Named placeholders only (Python: `_("%(name)s gespeichert") % {"name": ...}`;
  i18next: `{{name}}`). Plurals use `ngettext` / i18next `_one`/`_other`.
- One PR owns `locale/` at a time; frontends own their own locale directories.

---

# Phase 0 - Inventory and foundations

**RBAC: START NOW** - every task in this phase is free of RBAC-owned paths (see the concurrency table above).

## Task 0.1: String inventory scanner

**Done 2026-12-13** - merged in `115658c75` (P0 foundation).

**Files:**
- Create: `scripts/i18n_inventory.py`
- Create: `scripts/tests/test_i18n_inventory.py`
- Create (generated): `docs/topics/guides/i18n-inventory.md`

**Steps:**

1. Write failing tests in `scripts/tests/test_i18n_inventory.py`:
   - Python fixture with `messages.success(request, "Gespeichert")`,
     `raise ValidationError("Fehler")`, `label="Name"`, `help_text="Hilfe"` is counted.
   - A template fixture with text nodes, `title="..."`, `aria-label="..."`, a
     `<script>` block and a `{% translate %}` block: only unwrapped text is counted.
   - A TSX fixture with JSX text and `placeholder="..."`: counted.
   - Exclusion test: paths under `node_modules/`, `.venv/`, `.install/`, `*/coverage/`,
     `htmlcov/`, `*/static/` (built output), `migrations/` and `__tests__/` are ignored.
2. Run: `pytest scripts/tests/test_i18n_inventory.py -v`
   Expected: FAIL (`ModuleNotFoundError: scripts.i18n_inventory`).
3. Implement `scripts/i18n_inventory.py`:
   - `--root .`, `--format markdown|json`, `--app <name>`, `--output PATH`.
   - Python: `ast` walk; flag string literals passed to `messages.*`,
     `ValidationError`, `add_error`, `HttpResponse`, `label=`, `help_text=`,
     `error_messages`, `verbose_name`, `choices`.
   - Templates: HTML parser; text nodes and translatable attributes
     (`title`, `alt`, `aria-label`, `placeholder`, `value` on buttons/inputs),
     `<script>` bodies; skip content inside `{% translate %}`/`{% blocktranslate %}`.
   - Frontends: TS/JS regex + JSX text scan per app; skip `__tests__`, `*.test.*`,
     `src/i18n/locales`.
   - Output: per app/area a table of counts plus the top files, and a total.
4. Run: `pytest scripts/tests/test_i18n_inventory.py -v` -> PASS.
5. `python3 scripts/i18n_inventory.py --root . --format markdown --output docs/topics/guides/i18n-inventory.md`
6. `black scripts/i18n_inventory.py && pytest scripts/tests/test_i18n_inventory.py`
7. Commit: `feat(i18n): add string inventory scanner`

**Exit:** committed inventory doc; numbers used by later tasks instead of guesses.

---

## Task 0.2: Backend runtime foundation (no visible change)

**Done 2026-12-13** - merged in `115658c75` (P0 foundation).

**Depends on:** 0.1.

**Files:**
- Modify: `league_manager/settings/base.py` (lines ~83 middleware, ~183 i18n block)
- Modify: `league_manager/urls.py` (add `path("i18n/", include("django.conf.urls.i18n"))`)
- Modify: `container/app.Dockerfile` (builder: `gettext`; compile + copy catalogs)
- Create: `locale/de/LC_MESSAGES/django.po`, `locale/en/LC_MESSAGES/django.po`
- Create: `league_manager/checks.py` + `league_manager/apps.py` registration
- Create: `scripts/check_i18n_backend.py`
- Create: `scripts/tests/test_check_i18n_backend.py`
- Create: `league_manager/tests/test_i18n_foundation.py`

**Steps:**

1. Write failing tests in `league_manager/tests/test_i18n_foundation.py`:
   - `LANGUAGES == [("de", "Deutsch")]` (English added per surface in Phase 5).
   - `LANGUAGE_CODE == "de"`; `LOCALE_PATHS == [BASE_DIR / "locale"]`.
   - Middleware order: `SessionMiddleware` < `LocaleMiddleware` < `CommonMiddleware`.
   - `client.get("/i18n/setlang/")` rejects `language=en` under the German-only
     `LANGUAGES` (no 500; language stays `de`).
   - A small template rendered with `translation.override("en")` returns the English
     msgstr from `locale/en` (use a test-only catalog entry or a known Django string).
2. Run: `pytest league_manager/tests/test_i18n_foundation.py -v` -> FAIL.
3. Apply settings:
   ```python
   LANGUAGE_CODE = "de"
   LANGUAGES = [("de", "Deutsch")]
   LOCALE_PATHS = [BASE_DIR / "locale"]
   # middleware: after SessionMiddleware, before CommonMiddleware
   "django.middleware.locale.LocaleMiddleware",
   ```
4. Create `locale/` catalogs:
   `python manage.py makemessages -l de -l en --ignore=node_modules --ignore=.venv --ignore=.install --ignore=htmlcov --ignore=coverage --ignore='*/coverage/*'`
5. Docker: add `gettext` to the builder `apt install`; after the source is copied run
   `python manage.py compilemessages`; copy `locale/` from the builder into the final
   stage (`COPY --from=app-builder /app/locale ${APP_DIR}/locale`).
6. Add `league_manager/checks.py` system check `i18n.E001`: every language in
   `LANGUAGES` that has a `.po` must have a compiled `.mo`. Register it in
   `LeagueManagerConfig.ready()`. Test: missing `.mo` raises the check error.
7. Write `scripts/check_i18n_backend.py`:
   - Reuses the inventory scanner; fails if unwrapped user-facing strings exist outside
     `scripts/i18n_allowlist.txt` (create the allowlist with reviewed entries:
     maintenance HTML, technical strings, etc.).
   - `--update-allowlist` prints new candidates, never writes silently.
   - Tests in `scripts/tests/test_check_i18n_backend.py` (clean file passes, dirty file
     fails, allowlisted file passes).
8. Verify:
   ```
   python manage.py makemessages -l de -l en
   python manage.py compilemessages
   python manage.py check
   python3 scripts/check_i18n_backend.py
   black . && pytest league_manager/tests scripts/tests -v
   ```
9. Update `.circleci/scope-mapping.txt`: `locale/.*` maps to the Python shards and
   `run-images true` (and add `packages/ls-i18n/.*` in Task 0.3 to every frontend shard
   that consumes it plus `run-images true`). Run `python3 scripts/check_scope_coverage.py`.
10. Commit: `feat(i18n): wire Django gettext foundation`

**Exit:** catalogs compile, checks registered, no rendered output changes for `de`.

---

## Task 0.3: Frontend shared package `packages/ls-i18n`

**Done 2026-12-13** - merged in `115658c75` (P0 foundation).

**Depends on:** 0.1. Can run in parallel with 0.2 (different files).

**Files:**
- Create: `packages/ls-i18n/package.json`, `tsconfig.json`, `vitest.config.ts`,
  `eslint.config.mjs`, `README.md`
- Create: `packages/ls-i18n/src/index.ts`
- Create: `packages/ls-i18n/src/createI18n.ts`
- Create: `packages/ls-i18n/src/useTypedTranslation.ts`
- Create: `packages/ls-i18n/src/LanguageSelector.tsx`
- Create: `packages/ls-i18n/src/language.ts` (cookie read/write, detection)
- Create: `packages/ls-i18n/src/testConfig.ts`, `src/renderWithI18n.tsx`
- Tests: `packages/ls-i18n/src/*.test.ts(x)`
- Modify: `packages/ls-client/src/http.ts`, `packages/ls-client/src/index.ts`
  (add `setLanguageProvider(fn: () => string)` and send `Accept-Language`)
- Modify: `packages/ls-client/src/http.test.ts`

**Steps:**

1. Failing tests first:
   - `language.test.ts`: precedence `django_language` cookie -> `localStorage` ->
     `navigator`; `writeLanguage("en")` produces
     `django_language=en; Path=/; SameSite=Lax` (plus `Secure` when
     `location.protocol === "https:"`); a nested route still writes `Path=/`.
   - `createI18n.test.ts`: `de` fallback, namespaces, `lng` override, missing key
     handler only when `strict: true`.
   - `LanguageSelector.test.tsx`: renders nothing when `hidden` prop is true; switches
     language and writes cookie + localStorage + `<html lang>`.
   - `testConfig.test.ts`: accepts `lng` (default `de`) so existing apps can keep `en`.
   - `ls-client http.test.ts`: request includes `Accept-Language` when a provider is set.
2. Run: `npm --prefix packages/ls-i18n install && npm --prefix packages/ls-i18n run test:coverage`
   -> FAIL.
3. Implement the package (source package, `exports` -> `src/index.ts`, peer deps
   `i18next`/`react-i18next` matching `27.2.11`/`18.0.3`, `file:` consumption).
4. Add to `packages/ls-client`: provider setter and header injection.
5. Run:
   ```
   npm --prefix packages/ls-i18n run test:coverage   # 100% thresholds
   npm --prefix packages/ls-i18n run eslint
   npm --prefix packages/ls-client run test:coverage
   npm --prefix packages/ls-client run eslint
   ```
6. Add `packages/ls-i18n/.*` to `.circleci/scope-mapping.txt` for every frontend shard
   that consumes it plus `run-images true`; run `python3 scripts/check_scope_coverage.py`.
7. Commit: `feat(i18n): add shared ls-i18n package and Accept-Language provider`

**Exit:** package green with 100% coverage; nothing imports it in production yet.

---

## Task 0.4: ADR and contributor guide

**Done 2026-12-13** - merged in `115658c75` (P0); ADR 0033 later superseded the catalog/key part.

**Files:**
- Create: `docs/topics/architecture/adr/00XX-i18n-strategy.md` (next free number)
- Modify: `docs/topics/architecture/adr/README.md` (index)
- Modify: `docs/topics/guides/contributor-guide.md` (new "Internationalization" section)
- Modify: `docs/topics/guides/README.md` if needed

**Content:** German source + English target; backend gettext catalog layout; frontend
`ls-i18n` namespaces; `django_language` cookie as source of truth with `Path=/`;
visibility gates (extraction -> German-only runtime -> English per surface); event
labels by stable code; what is never translated; how to add a string (backend and
frontend examples); how to run extraction/parity checks.

**Verify:** `python3 scripts/check_adr_index.py` (if present) and a docs link check.
**Commit:** `docs(i18n): add i18n strategy ADR and contributor guide`

---

# Phase 1 - Backend Python extraction

**RBAC: SPLIT** - 1.1 for `accounts`/`share` can start now; `core`/`home`/`journey` wait for W5; 1.2-1.4 wait for W5/W6; 1.5 waits for W5 except `league_table` (coordinate).

Every task in this phase follows the same procedure; per-task notes list the specifics.

## Procedure (repeat per batch)

1. `python3 scripts/i18n_inventory.py --app <apps>` -> task list.
2. Wrap strings: `gettext_lazy` at module level, `gettext` in request code,
   `format_lazy` for compositions. Add `from django.utils.translation import ...`.
3. `python manage.py makemessages -l de -l en` (same ignores as 0.2).
4. `python manage.py makemigrations --check --dry-run`:
   - Expected: "No changes detected" or only deliberate `AlterField` migrations for
     `choices`/`verbose_name`. If an unexpected migration appears, stop and report.
5. Fill `locale/en/LC_MESSAGES/django.po` for the batch's msgids (no fuzzy entries).
6. `python manage.py compilemessages`.
7. Add `translation.override("en")` tests: one `messages.*`, one form error, one API
   `ValidationError`, one template per touched app.
8. `python3 scripts/check_i18n_backend.py` -> clean outside allowlist.
9. `black . && pytest <app test paths> -v` plus the full suite if time allows.
10. Commit: `feat(i18n): extract backend strings from <apps>`

## Task 1.1: `core`, `league_manager`, `accounts`, `home`, `share`, `journey`

**Done 2026-12-13 (START NOW subset)** - `accounts`, `share` and `league_manager` merged with semantic keys and app catalogs (rework #3020); `core`/`home`/`journey` parked for RBAC W5.

**Notes:** menu labels (`core/base_menu.py`, `league_manager/constants.py`), home
cards, share views/templates context, journey progress API error text, maintenance and
DB-guard HTML in `league_manager/middleware/` and `views.py`.
**Test paths:** `pytest core league_manager/tests accounts home share journey -v`
**Commit:** `feat(i18n): extract backend strings from core and shared apps`

## Task 1.2: `gamedays`, `gameevents`

**Notes:** largest domain surface. `gamedays`: messages in `views.py`,
`season_rollover_views.py`, form labels, model choices. `gameevents`: serializer
`ValidationError`s are API contract text - translate the message, keep field keys and
event `wire` values unchanged.
**Test paths:** `pytest gamedays gameevents -v`
**Commit:** `feat(i18n): extract backend strings from gamedays and gameevents`

## Task 1.3: `officials`

**Notes:** largest string count (28 messages, 13 validations, 59 form labels).
Includes import views, self-service signup, license checks, Moodle report.
**Test paths:** `pytest officials -v`
**Commit:** `feat(i18n): extract backend strings from officials`

## Task 1.4: `passcheck`, `teammanager`

**Notes:** passcheck eligibility messages (several composed f-strings - convert to
named-placeholder translations), teammanager CSV import errors (currently uppercase
German).
**Test paths:** `pytest passcheck teammanager -v`
**Commit:** `feat(i18n): extract backend strings from passcheck and teammanager`

## Task 1.5: `access`, `dbaccess`, `league_table`, `matchreport`

**Notes:** dbaccess audit/permission messages and form labels; league_table config
form labels; matchreport CSV **headers and report titles only** - column keys that
clients parse stay stable. No PDF exists.
**Test paths:** `pytest access dbaccess league_table matchreport -v`
**Commit:** `feat(i18n): extract backend strings from access, dbaccess, league_table and matchreport`

**Phase exit:** `python3 scripts/check_i18n_backend.py` clean outside allowlist;
`makemessages` produces no diff; all backend tests green in both languages.

---

# Phase 2 - Backend templates

**RBAC: SPLIT** - base/errors, `share`, `liveticker`, `league_manager` and `scorecard` v1 templates can start now; other apps wait for their wave (W5/W6).

## Procedure (repeat per batch)

1. Ensure the template (or its base) has `{% load i18n %}`.
2. Wrap: `{% translate "Text" %}`; for variable text
   `{% blocktranslate trimmed with name=obj.name %}...{% endblocktranslate %}`;
   plurals with `count`.
3. Inline `<script>` strings: build a dict in the view/context and emit
   `{{ i18n_strings|json_script:"i18n-strings" }}`; JS reads
   `JSON.parse(document.getElementById("i18n-strings").textContent)`.
4. Attributes (`title`, `aria-label`, `alt`, `placeholder`) are wrapped too.
5. `python manage.py makemessages -l de -l en`; fill `en`; `compilemessages`.
6. `python3 scripts/check_i18n_backend.py` (template mode) -> clean outside allowlist.
7. Render tests: add/extend view tests asserting a German and an English rendering
   (`translation.override("en")`) for one page per app.
8. `black . && pytest <app tests> -v`
9. Commit: `feat(i18n): extract template strings from <apps>`

## Task 2.1: `base.html`, shared includes, error pages, shells

**Files:** `league_manager/templates/base.html` (line 18 `lang`), `templates/includes/*`,
`templates/utils/*`, `templates/partials/*`, `db_error.html`, 403/404/500 templates,
`scorecard_v2/index.html`, `share` widget shell, liveticker shell, frontend
`index.html` files with hardcoded `<noscript>` text, plus
`gameday_designer/templates/gameday_designer/index.html`,
`journey/templates/journey_dashboard/index.html` and `help_chat/index.html` (hardcoded
`<title>` and `lang="de"`).
**Notes:** `lang="{{ LANGUAGE_CODE }}"`; no switcher yet. Shells that are pure static
HTML get their text wrapped only if they are Django-rendered; static shells get strings
from the frontend catalog instead.
**Verify:** `pytest league_manager/tests -v`
**Commit:** `feat(i18n): extract shared template and error page strings`

## Task 2.2: `officials` templates (24)

**Verify:** `pytest officials -v`
**Commit:** `feat(i18n): extract officials template strings`

## Task 2.3: `gamedays` (16), `league_table` (3), `matchreport` (2), `liveticker` (3)

**Verify:** `pytest gamedays league_table matchreport liveticker -v`
**Commit:** `feat(i18n): extract gamedays, league table, matchreport and liveticker templates`

## Task 2.4: `dbaccess` (9), `teammanager` (9), `passcheck` (7), `home` (2), `journey` (2), `share` (2)

**Verify:** `pytest dbaccess teammanager passcheck home journey share -v`
**Commit:** `feat(i18n): extract remaining app template strings`

## Task 2.5: `league_manager` shared templates (~22) and `scorecard`/`scorecard_v2` Django shells

**Verify:** `pytest league_manager scorecard scorecard_v2 -v`
**Commit:** `feat(i18n): extract shared layout and scorecard shell strings`

**Phase exit:** no hardcoded German text nodes outside the allowlist; `makemessages`
clean.

---

# Phase 3 - Frontend foundation and pilot

**RBAC: START NOW** - `help_chat`, `journey_dashboard` and the tooling are not in any RBAC lane.

## Task 3.1: Extraction tooling and key parity

**Done 2026-12-13** - merged in `eda4f5a10` (#3022): `i18next-parser` config, key parity script, generated `eventKeys`.

**Files:**
- Create: `packages/ls-i18n/i18next-parser.config.mjs`
- Create: `packages/ls-i18n/scripts/check-parity.mjs`
- Create: `packages/ls-i18n/src/eventKeys.ts` (generated list of event codes)
- Modify: each app `package.json` (`i18n:extract`, `i18n:check` scripts)
- Tests: `packages/ls-i18n/src/eventKeys.test.ts`, `scripts/check-parity.test.ts`

**Steps:**
1. Failing tests: parity fails when `de` has a key missing in `en` (and vice versa)
   and when a plural form is missing; event keys contain every code from
   `gameevents/sport/flag_football_5v5.json`.
2. `i18next-parser` config: input `src/**/*.{ts,tsx,js,jsx}`, ignore
   `src/**/__tests__/**`, output `src/i18n/locales/$LOCALE/$NAMESPACE.json`,
   `keepRemoved: false`, `sort: true`, namespaces from `[A-Z]` markers or a default list.
3. `check-parity.mjs <app-dir>` compares `de` vs `en` key sets recursively and exits 1
   with the missing keys.
4. Run: `npm --prefix packages/ls-i18n run test:coverage` -> PASS.
5. Commit: `feat(i18n): add frontend extraction and key parity tooling`

## Task 3.2: Migrate `journey_dashboard` to `ls-i18n`

**Files:** `journey_dashboard/package.json`, `src/i18n/config.ts`,
`src/i18n/testConfig.ts`, `src/i18n/useTypedTranslation.ts`, `src/main.tsx`,
`src/i18n/locales/**` (keep values), all `t()` call sites if the hook signature changes.

**Steps:**
1. Baseline: `python3 scripts/verify_app.py --app journey-dashboard` -> record result.
2. Replace the local config with `createI18n({ namespaces, resources, fallbackLng: 'de' })`
   from `ls-i18n`; keep the current detection order (`localStorage`, `navigator`) - the
   cookie precedence change happens only in Phase 5.
3. Keep `testConfig` at `lng: 'en'` (existing tests assert English).
4. Extract remaining hardcoded strings (inventory: ~10) -> `npm --prefix journey_dashboard run i18n:extract`
   -> fill `en` -> `npm --prefix journey_dashboard run i18n:check`.
5. `python3 scripts/verify_app.py --app journey-dashboard` -> green, same as baseline.
6. Commit: `refactor(i18n): migrate journey_dashboard to shared ls-i18n`

## Task 3.3: Pilot `help_chat`

**Files:** `help_chat/package.json`, `help_chat/src/*.jsx`, new
`help_chat/src/i18n/{config.ts,locales/de,locales/en}`, `help_chat/src/main.jsx`,
`scripts/verify_app.py` (add `help-chat`), `help_chat/eslint.config.mjs`,
`help_chat/vitest.config.*`.

**Steps:**
1. Add `ls-i18n`, `i18next`, `react-i18next` as `file:`/pinned deps; add a
   `test:coverage` script (alias of the existing `vitest run --coverage`, with
   `@vitest/coverage-v8` installed so it emits `coverage/coverage-final.json`) because
   `verify_app.py` runs `npm run test:coverage` explicitly; `typecheck` stays optional
   for this JS app. Then add a `verify` script calling
   `python3 ../scripts/verify_app.py --app help-chat`.
2. Add `help-chat` to `scripts/verify_app.py` `APPS` and to `.circleci/scope-mapping.txt`
   if new paths are not covered.
3. Wrap all JSX text/attributes; extract with `i18n:extract`; fill `en`; `i18n:check`.
4. Keep the language selector **not rendered**.
5. Tests: `npm --prefix help_chat run test:coverage && python3 scripts/verify_app.py --app help-chat`.
6. Commit: `feat(i18n): extract help_chat strings as the frontend pilot`

**Phase exit:** two apps on the shared package; parity check works; no visible change.

---

# Phase 4 - Frontend rollout

**RBAC: SPLIT** - `liveticker`, `scorecard` and `share` can start now; `passcheck`/`scorecard_v2` wait for W6; `gameday_designer` waits for W5; the `ls-client` vocabulary change is a coordinate.

## Reusable checklist (apply per app)

1. **Baseline:** run `python3 scripts/verify_app.py --app <name>` on the branch tip;
   record test/lint/build status.
2. **Install:** add `ls-i18n` (`file:`), i18next/react-i18next at the versions the package
   declares as peers; update that app's `package-lock.json`.
3. **Locales:** create `src/i18n/locales/{de,en}/{ui,domain,validation,modal,error,common}.json`
   (only the namespaces the app needs).
4. **Config:** `src/i18n/config.ts` calling `createI18n`; import in `src/main.*`;
   `src/i18n/testConfig.ts` with `lng: 'de'` for new apps (existing apps keep `en`).
5. **Extract:** replace every user-facing literal with `t('ns:key')`; add `Trans` for
   rich text; named interpolation; plural keys.
6. **Event labels:** `t('event.' + code, labelOf(code))` with the generated code list.
7. **Tests:** update text queries; add `renderWithI18n` helper; add one `en` render test;
   add a parity test.
8. **Verify:** `npm --prefix <app> run i18n:check && python3 scripts/verify_app.py --app <name>`.
9. **Lint:** enable `react/jsx-no-literals` incrementally on migrated directories with an
   allowlist after a dry run (`npm --prefix <app> run eslint` must stay at 0 errors).
10. **Commit:** `feat(i18n): extract <app> strings`.

## Task 4.0: Event vocabulary keys (`packages/ls-client`)

**Files:** `packages/ls-client/src/vocabulary.ts`, `vocabulary.contract.ts`,
`vocabulary.contract.test.ts`, `scripts/generate-vocabulary.mjs` if it is the generator.
**Steps:** keep `wire`/`code`/`label` as-is; export `EVENT_CODES` (already exists) and a
`eventLabelKey(code)` helper returning `event.<code>`; contract test: every code has a
key and `labelOf(code)` is a non-empty fallback. `npm --prefix packages/ls-client run test:coverage`.
**Commit:** `feat(i18n): expose stable event label keys from ls-client`

## Task 4.1: `passcheck` frontend

**Notes:** 41 files, German UI; `passcheck` templates are separate (Phase 2).
**Verify:** `python3 scripts/verify_app.py --app passcheck`
**Commit:** `feat(i18n): extract passcheck frontend strings`

## Task 4.2: `liveticker`

**Notes:** JS/Redux. Also replace hardcoded `de-DE` formatting in `src/v2/format.ts`
with locale-aware `Intl` using the active language (keep `de-DE` as the German default).
**Verify:** `python3 scripts/verify_app.py --app liveticker`
**Commit:** `feat(i18n): extract liveticker strings and localize formatting`

## Task 4.3: `scorecard`

**Notes:** legacy JS/Redux, still live. Same checklist.
**Verify:** `python3 scripts/verify_app.py --app scorecard`
**Commit:** `feat(i18n): extract scorecard strings`

## Task 4.4: `share`

**Notes:** embedded on third-party sites. Precedence: cookie -> localStorage ->
navigator, with a graceful fallback when storage is blocked (iframe/sandbox). Add a test
that simulates unavailable `localStorage` and cookies.
**Verify:** `python3 scripts/verify_app.py --app share`
**Commit:** `feat(i18n): extract share widget and generator strings`

## Task 4.5: `scorecard_v2` (split into sub-PRs)

**Sub-PRs:** (a) app shell/session/start confirmation; (b) play sheets (`play/*`,
`FieldPositionSheet`, `QuarterbackSheet`, `SpielzugSheet`); (c) `EditSheet` + penalty;
(d) settings/offline/device/error states; (e) remaining screens.
**Notes:** 230 files / ~63k lines - do not attempt in one PR. PWA offline strings may be
needed in a service worker context (no `t()` there): use a pre-built JSON bundle.
**Verify per sub-PR:** `python3 scripts/verify_app.py --app scorecard-v2`
**Commit:** `feat(i18n): extract scorecard_v2 <area> strings`

## Task 4.6: `gameday_designer`

**Notes:** already has 402 keys and a visible selector. Migrate catalogs to
`ls-i18n` without changing detection, keep `testConfig` at `lng: 'en'`, complete the
remaining hardcoded strings found by inventory (e.g. `TemplateLibraryModal`,
`SaveTemplateSheet`, `TeamPickerStep`).
**Verify:** `python3 scripts/verify_app.py --app gameday-designer`
**Commit:** `refactor(i18n): migrate gameday_designer to shared ls-i18n and finish extraction`

**Phase exit:** per app, key parity passes and no user-facing literal remains outside the
allowlist.

---

# Phase 5 - Language UX, translations, QA

**RBAC: PARTIAL** - translation work (5.2) is safe; enabling English (5.1) waits until the RBAC go-live; stage QA (5.3) shares the single stage slot and must be coordinated.

## Task 5.1: Enable English per surface

**Files:** `league_manager/settings/base.py` (`LANGUAGES += ("en", "English")`),
`league_manager/templates/base.html` (switcher), new-app headers (render
`LanguageSelector`), `packages/ls-i18n/src/language.ts` (cookie precedence enabled).
**Steps:**
1. Failing tests: `set_language` accepts `en`; a Django page with
   `django_language=en` renders English; cookie `de` + `localStorage=en` -> cookie wins;
   a switch from a nested SPA route updates the cookie and `/api/` response language.
2. Enable `en` only for surfaces whose parity check passes; document the list in the ADR.
3. `python3 scripts/verify_app.py` for every app; `pytest`.
4. Commit: `feat(i18n): expose English per completed surface`

**Status 2026-12-19:** implemented on `i18n/5-1-enable-english-per-surface`.
English is enabled on every parity-clean surface (all 8 frontend apps + the
backend catalogs): the Django header carries a language switcher, passcheck and
scorecard_v2 render the shared `LanguageSelector`, and every app detects the
`django_language` cookie first. The enabled surface list is in ADR 0032.

## Task 5.2: Translation completion and review

**Files:** `locale/{de,en}/LC_MESSAGES/django.po`, every app's `src/i18n/locales/*`.
**Steps:** fill every `en` msgstr (no fuzzy/empty entries); review German msgids for
typos only after extraction is complete; run:
```
python manage.py makemessages -l de -l en && python manage.py compilemessages
npm --prefix packages/ls-i18n run check:parity -- --app <each app>
```
**Commit:** `feat(i18n): complete English translations`

## Task 5.3: Stage QA and help topic

**Steps:** `./container/deploy.sh stage`; exercise each app in `de` and `en`
(login, gameday, passcheck, scorecard, designer, liveticker, share, help chat); capture
screenshots; verify `<html lang>`, API error language, cookie persistence; add the help
topic via the `add-help-topic` skill.
**Commit:** `docs(help): add language setting help topic`

---

# Phase 6 - Enforcement and maintenance

**RBAC: COORDINATE** - CI mapping and `AGENTS.md`/guides are shared with the RBAC coordinator.

## Task 6.1: CI guards

**Files:** `.circleci/scope-mapping.txt` (if new paths), `scripts/check_i18n_backend.py`
(wire into continue.yml), app `package.json` (`i18n:check` in `verify`), ESLint configs
(`react/jsx-no-literals` per migrated app).
**Steps:** add the stale-catalog check
(`makemessages && git diff --exit-code locale/`), the frontend parity check, and the
incremental `jsx-no-literals` rules; run `python3 scripts/check_scope_coverage.py`.
**Commit:** `ci(i18n): enforce catalog freshness, key parity and literal-free JSX`

## Task 6.2: Documentation update

**Files:** every touched app's `AGENTS.md`, `docs/topics/guides/contributor-guide.md`,
the ADR, the inventory doc.
**Commit:** `docs(i18n): document i18n workflow per app`

---

# Appendix A - Command reference

```bash
# Backend
python manage.py makemessages -l de -l en --ignore=node_modules --ignore=.venv --ignore=.install --ignore=htmlcov --ignore=coverage --ignore='*/coverage/*'
python manage.py compilemessages
python manage.py makemigrations --check --dry-run
python3 scripts/check_i18n_backend.py
black . && pytest -v

# Frontend
npm --prefix packages/ls-i18n run test:coverage
npm --prefix packages/ls-i18n run check:parity -- --app <app-dir>
npm --prefix <app> run i18n:extract
python3 scripts/verify_app.py --app <name>
```

# Appendix B - Classification rules

| Text | Translate? |
|---|---|
| Button/heading/label/help/placeholder/aria-label/alt | Yes |
| User-facing error/validation message | Yes |
| CSV column header users read | Yes (keep machine keys stable) |
| Event display label | Yes, keyed by stable `code` |
| Event `wire` value, API field name, URL, CSS class | No |
| Log/debug/exception class name | No |
| User-entered data (team, league, gameday names) | No |
| Brand names ("LeagueSphere") | No |

# Appendix C - Per-app exit checklist

- [ ] `de` and `en` key sets identical
- [ ] No user-facing literal outside the allowlist
- [ ] `test:coverage`, `eslint`, `typecheck`, `build` green (`verify_app.py`)
- [ ] One `en` render test
- [ ] `Accept-Language` sent on API calls
- [ ] `<html lang>` follows the active language
- [ ] Language selector not rendered (until Phase 5)
- [ ] `AGENTS.md` updated

# Appendix D - Subagent dispatch notes

- One task per subagent; include this document's task section and the global rules.
- Serialize: `locale/`, `packages/ls-i18n`, `package.json`/lockfiles of the same app, and
  shared settings files.
- Parallelize: different apps in Phase 1/2/4, docs, inventory tooling.
- Every subagent must report the exact commands it ran and their output; review that
  before accepting a task as done.
- If a subagent changes tests to make them pass, reject the task.
