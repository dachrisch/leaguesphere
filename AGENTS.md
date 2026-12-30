# AGENTS.md

This file provides guidance to all autonomous agents working in this repository.

## 📋 Quick Reference: Essential Commands

> **Linked worktree?** Run Python commands with `.venv/bin/python ...` (for
> example `.venv/bin/python -m pytest`) and do not run `uv sync`, `uv run`
> (unless `--no-sync`), `uv add`, `npm ci`, or `npm install` — see
> "Linked git worktrees: shared Python/Node env" below.

### Backend (Python/Django)
```bash
# Install dependencies (primary checkout only; linked worktrees: python3 scripts/worktree_env.py)
uv sync --extra test  # primary checkout only

# Run migrations
python manage.py migrate

# Format code (REQUIRED before pushing)
black .

# Run all tests (requires LXC test DB — see Testing section)
pytest

# Run a single test file
pytest accounts/tests.py -v

# Run tests in parallel
pytest -n auto
```

### Frontend (React/Vite — run from app directory like `gameday_designer/`, `passcheck/`, etc.)
```bash
# Install dependencies (primary checkout only; linked worktrees: python3 scripts/worktree_env.py)
npm install  # primary checkout only

# Build
npm run build

# Run tests
npm run test:run

# Lint (REQUIRED before pushing — CI blocks merge on errors)
npm run eslint

# Everything CI runs for this app, including the diff-scoped branch gate
npm run verify

# Run dev server
npm run dev
```

**Shared frontend client:** apps consume `packages/ls-client` via
`"ls-client": "file:../packages/ls-client"` (no root `package.json`, no npm
workspaces). Validate the plumbing with
`python3 scripts/tests/test_ls_client_packaging.py` and the package itself with
`npm --prefix packages/ls-client run test:coverage`. The package also hosts the
shared journey-event helper (`createTrackEvent`/`selectTrackEvent`); each app
keeps a one-line switch and its original body as `trackEvent.legacy.ts`. ESLint
enforces the frontend boundaries: no tests/testdata from production source, no
cross-app source imports, and axios only through the shared client (scorecard
v1 is the documented exception until N4). See
`docs/topics/architecture/adr/0027-frontend-client-packaging.md`.

### Database & Infrastructure
```bash
# Spin up fresh LXC test database
./container/spinup_test_db.sh --fresh

# Set up test DB environment variable (REQUIRED for running tests)
export MYSQL_HOST=$(lxc list servyy-test --format json | jq -r '.[0].state.network.eth0.addresses[] | select(.family=="inet") | .address' | head -n 1)
```

### Load Testing & Monitoring
```bash
# Run k6 load test (ramping 1→10 virtual users over 10 minutes)
k6 run load-test-k6.js

# Monitor results in production Grafana dashboard
# https://monitor.lehel.xyz/ → k6 Load Testing dashboard
```

See **[Infrastructure Performance Policy](docs/topics/deployment/performance-policy.md)** for performance standards and automated checking. See **[Infrastructure Policy](docs/topics/deployment/infrastructure-policy.md)** and **[Contributor Guide § Version Management](docs/topics/guides/contributor-guide.md#-version-management-automated-via-release-please)** for deployment and release workflows. CI is path-scoped (runs only affected tests) — see **[Scoped CI](docs/topics/deployment/scoped-ci.md)**.

### First-Time Frontend Setup (Any React App)
```bash
# From app directory (e.g., gameday_designer/, passcheck/, liveticker/, etc.)
cd gameday_designer

# Install dependencies (primary checkout only; linked worktrees: python3 scripts/worktree_env.py)
npm install  # primary checkout only

# Start dev server (runs on http://localhost:5173)
npm run dev

# In another terminal, run tests
npm run test:run

# Verify linting (CI blocks merge on errors)
npm run eslint
```

### Command & config reference (alternative forms)
```bash
# Frontend apps can also be driven from the repo root
npm --prefix gameday_designer/ run build
npm --prefix gameday_designer/ run test:run
npm --prefix gameday_designer/ run watch

# Required environment variables (see .env_template)
export SECRET_KEY="..." MYSQL_HOST="127.0.0.1" MYSQL_DATABASE="..." MYSQL_USER="..." MYSQL_PASSWORD="..."

# Production-like local run / faster tests / e2e
uv run gunicorn -b 0.0.0.0:8000 league_manager.wsgi  # linked worktrees: add --no-sync or use .venv/bin/gunicorn
pytest --nomigrations
uv run playwright install chromium --with-deps  # linked worktrees: add --no-sync
uv run pytest gameday_designer/tests/e2e/ -v --ds=test_settings  # linked worktrees: add --no-sync or use .venv/bin/python -m pytest
```
Key config: `pyproject.toml` (deps, versions, packaging), `pytest.ini`, `test_settings.py`,
`league_manager/settings/` (`base.py` + env-selected `dev.py`/`prod.py`/`test_sqlite.py`),
`.circleci/scope-mapping.txt`/`scope-exclude.txt`, `renovate.json`.

### Linked git worktrees: shared Python/Node env

A linked worktree (`git rev-parse --git-dir` != `--git-common-dir`) must not
run `uv sync`, `uv run` (unless `--no-sync`), `uv add`, `npm ci`, or `npm install`:
those write dependencies into the shared venv/node_modules. Its dependencies
are shared, lockfile-keyed and linked by the repo helper:

```bash
python3 scripts/worktree_env.py           # after `git worktree add` or lockfile changes
python3 scripts/worktree_env.py --relink  # convert an existing worktree
```

After that use `.venv/bin/python -m pytest ...` / `.venv/bin/python manage.py
...` and `npm --prefix <app> run ...`. For dependency changes use lockfile-only
commands: if you change `pyproject.toml`, run `uv lock` and then the helper; if
you change an app's `package.json` (including its `file:` dependency on
`packages/ls-client`), run `npm --prefix <app> install --package-lock-only` and
then the helper. After a branch switch that brings a different `uv.lock` or
`package-lock.json`, just re-run the helper. `--relink` converts an existing
`.venv` (must contain `pyvenv.cfg`) or `node_modules` (must contain
`.package-lock.json`) and refuses anything else. Shared stores live in
`<primary-checkout-parent>/.leaguesphere-shared`; set `LEAGUESPHERE_SHARED_ENV`
to override that path, but keep it scoped to one primary clone (GC only scans
that clone's worktrees). Run `python3 scripts/worktree_env.py --gc` to reclaim
stores no live worktree references. The primary checkout keeps its own `.venv`
and `node_modules` and may still use `uv sync` / `uv run` / `uv add` / `npm ci`
/ `npm install`.

---

## 🏗 Architecture Overview

### System Design
LeagueSphere is a **hybrid Django + React** application for tournament management:

- **Backend (Django 6.1.3, pinned in `pyproject.toml`)**: REST API serving as the central hub. Manages data persistence, authentication (Knox tokens), complex scheduling logic, and player eligibility validation. Key modules: `gamedays` (core scheduling), `accounts` (auth), `league_table` (standings), `teammanager` (rosters).

- **Frontend (Multiple React Apps via Vite)**: Specialized applications built independently and integrated into Django's `static/` directory:
  - `gameday_designer`: Flowchart-based schedule builder
  - `passcheck`: Player eligibility verification interface
  - `liveticker`: Real-time fan updates
  - `scorecard`: On-field scoring entry
  - `journey_dashboard`: Game progress dashboard (shows gameday schedule and live score updates)

- **Database (MariaDB/MySQL)**: Central persistence layer. Test environment uses dedicated LXC container (`servyy-test`).

### Game Progress Dashboard Feature
A dedicated feature for viewing live game progress across a 21-day window (7 days past, 14 future):
- **View**: `GameProgressPageView` in `journey/progress_view.py` — signed-in template view (`LoginRequiredMixin`), deliberately not linked from menus for non-staff users
- **API**: `GameProgressViewSet` in `journey/api/progress_views.py` — read-only, signed-in API returning denormalized gameday + games + scores; `ClubMetricsView` in `journey/api/club_metrics.py` adds club metrics
- **Frontend**: `journey_dashboard/` React app displays paginated gameday schedule with live score updates
- **Query Optimization**: Uses `select_related()` for league/season and `prefetch_related()` for gameinfo/gameresult sets
- **Filters**: By league, season and club via query parameters

### Public venue map (#3245)
A no-login map of every club venue on OpenStreetMap (Leaflet + markercluster from CDN):
- **Page**: `/venues/map/` in `gamedays/venue_map.py` — server-rendered filters (league, season, association, category) and coverage list; the map JS loads markers and coverage from the JSON endpoint on page load and on every filter change.
- **API**: `GET /api/venues/map/` in `gamedays/api/venue_map.py` — read-only, query-flat, ETag'd markers + coverage list (clubs missing a venue/coordinates). Draft gamedays are hidden; no player data is exposed.
- **Data**: `Club` stores venue coordinates (`venue_latitude`/`venue_longitude`, `venue_coordinate_override`, `venue_geocoded_address`); `Club.save()` geocodes through Nominatim (rate-limited, identifying UA, disabled in tests) and `Gameday.venue` optionally points at the club venue with the legacy free-text address fallback. See `docs/topics/features/venue-map/overview.md`.

### Site header and omnisearch
The option D site chrome ([ADR 0034](docs/topics/architecture/adr/0034-navigation-catalogue-and-omnisearch.md)) is a navy 60 px desktop bar and a 64 px mobile bar rendered by `league_manager/templates/includes/site_header.html`, with shared brand tokens/assets (`league_manager/static/league_manager/css/brand.css`, `brand/`) and `site_header.css`/`site_header.js`. Every "Alle Bereiche" panel, mobile sheet and `/api/nav/search/` result reads the permission-filtered catalogue in [league_manager/navigation.py](league_manager/navigation.py) (built from each app's `get_menu_items`); the omnisearch widget is [omnisearch/](omnisearch/AGENTS.md) and the API is `NavSearchView` in `league_manager/navigation_api.py`. An app's `menu.py` entry automatically appears in the panels and search; standalone React apps (passcheck, scorecard, scorecard_v2) keep their own option D headers using the same brand tokens, while apps embedded in a `base.html` page must not add a second one. Details: [navigation feature doc](docs/topics/features/navigation/overview.md) and [league_manager/AGENTS.md](league_manager/AGENTS.md).

### Integration Pattern
All frontend apps communicate with Django via REST API (endpoints use `/api/` prefix). Frontend apps use Vite's `base` configuration to align with Django's static URL structure. The `collectstatic` command aggregates all built frontend assets for production delivery.

---

## 🗺 Module Guides (READ THE RELEVANT ONE FIRST)

Every module that has an `AGENTS.md` documents **that module's function, key files, models,
API/routes, and gotchas**. Before working inside a module, open its guide — it will save you from
getting lost or missing cross-module dependencies. `AGENTS.md` is the single, authoritative agent
guide in this repo; there are no platform-specific variants.

**Core backend**
- [gamedays/](gamedays/AGENTS.md) — **core domain**: Season/League/Team/Gameday/Gameresult + scheduling & results logic, club venues/geocoding and the public venue map (most apps depend on it)
- [league_manager/](league_manager/AGENTS.md) — Django **project config**: settings, root URLs, middleware, shared utils
- [accounts/](accounts/AGENTS.md) — authentication; session login and the **Knox tokens** API clients use
- [access/](access/AGENTS.md) — **multi-tenant RBAC**: grant kernel, tenant context, rollout switches, `/access/` pages, `/league-admin/`, audit and league export
- [gameevents/](gameevents/AGENTS.md) — **append-only event store**: v2 events, pure projector + replay, feed API, reconciliation/rebuild
- [notifications/](notifications/AGENTS.md) — **notification center**: catalog kinds, in-app inbox, email delivery queue and worker
- [league_table/](league_table/AGENTS.md) — standings, rankings, tie-break rulesets
- [officials/](officials/AGENTS.md) — referees: licensing, signups, assignments (+ Moodle report)
- [teammanager/](teammanager/AGENTS.md) — team/club/roster CRUD (uses gamedays models)
- [matchreport/](matchreport/AGENTS.md) — per-game match report generation (service-only)
- [journey/](journey/AGENTS.md) — Game Progress dashboard **backend** (read-only progress API)
- [home/](home/AGENTS.md) — personal home page (`/home/`): next gameday, checks, staff readiness/nudge
- [roster/](roster/AGENTS.md) — **roster domain**: players, per-season roster entries, participation, transfers, history (owns the roster tables; sibling of passcheck, port/API boundary)

**Hybrid (Django app + co-located React app in the same folder)**
- [passcheck/](passcheck/AGENTS.md) — player eligibility verification (TS, Context/hooks)
- [gameday_designer/](gameday_designer/AGENTS.md) — schedule-template builder (TS, table UI — not React Flow)
- [liveticker/](liveticker/AGENTS.md) — real-time score display (JS, Redux)
- [scorecard/](scorecard/AGENTS.md) — on-field scoring entry (JS, Redux; thin backend)

**Frontend-only**
- [share/](share/AGENTS.md) — public team/league widget and its embed surface
- [journey_dashboard/](journey_dashboard/AGENTS.md) — React app for the `journey` progress dashboard (TS)
- [scorecard_v2/](scorecard_v2/AGENTS.md) — the **default** PWA field app; `scorecard/` is legacy and being sunset ([status](docs/topics/features/legacy-app-sunset.md))
- [help_chat/](help_chat/AGENTS.md) — global in-app chat client (React/Vite, built into Django static; API in `league_manager/chat_agent/`)
- [omnisearch/](omnisearch/AGENTS.md) — header omnisearch widget (React/Vite TS, built into Django static; consumes `/api/nav/search/` through `packages/ls-client`)

**Installed apps without a module guide yet**
- `core/` — shared kernel: menu base, ETag, HTML/serializer/URL helpers and the `core.authz` port (imports no app)
- `dbaccess/` — temporary prod DB access requests, approvals, audit trail and credential reveal
- `container/`, `deployed/` — infrastructure (Docker/nginx/compose), not Django apps

> Note: `liveticker` and `scorecard` use **JavaScript + Redux**, while `passcheck`,
> `gameday_designer`, and `journey_dashboard` use **TypeScript + Context/hooks** — check the
> module guide before assuming a state pattern.

---

## ⚡ Query Optimization & Caching Patterns

**See [Performance Guide](docs/topics/deployment/performance-guide.md) for comprehensive standards and automated checking.**

### HTTP-Level ETag Caching
The `gamedays/api/views.py` implements ETag-based caching to reduce redundant data transfers:
- **Gameday List**: Uses `@condition(etag_func=generate_gameday_list_etag)` decorator with query parameters + row count + `Max(updated_at)` across all gamedays
- **Gameday Games**: Uses `generate_gameday_games_etag()` based on latest gameresult pk
- Returns HTTP 304 (Not Modified) when ETags match, preventing unnecessary response payload transfers

**When to use:** Always use ETags for read-heavy endpoints that serve large data structures. Include relevant query parameters, plus enough of the underlying state to change whenever the response would: a `Max(pk)`/count alone only detects rows being added or removed, not a field edit on an *existing* row (status flip, rename, etc.) — that silently served stale 304s for a gameday's Draft/Published badge after publishing (see `Gameday.updated_at`, `Gameday.save()`, and `gamedays/api/tests/test_gameday_list_etag_freshness.py`). Prefer a `Max(updated_at)` over an editable model, and make sure `save(update_fields=[...])` call sites don't quietly exclude it.

### Query Optimization with Prefetch & Select
The `GameProgressViewSet` demonstrates the optimization pattern:
```python
queryset = queryset.select_related(
    'league',
    'season',
).prefetch_related(
    'gameinfo_set',
    'gameinfo_set__gameresult_set',
)
```
- `select_related()`: Joins related objects (league, season) in a single query
- `prefetch_related()`: Batch-fetches related sets (gameinfos and their results) in separate queries
- **Critical for performance:** Every API endpoint returning gameday data should use these patterns

**When to use:**
- `select_related()`: Foreign keys / one-to-one relationships (use when relationships are mandatory)
- `prefetch_related()`: Reverse foreign keys / many-to-many (use to avoid N+1 queries)

### Mandatory Query Assertions in Tests
Every test touching the database **MUST** verify query count:
```python
with self.assertNumQueries(1):  # Exactly 1 query expected
    response = self.client.get('/api/gamedays/')
```
Query count must NOT increase with result set size (e.g., 10 gamedays = same query count as 1000).

---

## 🧪 Testing & Verification (MANDATORY)

**All code MUST pass verification before pushing to remote.**

### Backend Testing
```bash
# Set up test database (one-time or when fresh start needed)
./container/spinup_test_db.sh --fresh
export MYSQL_HOST=$(lxc list servyy-test --format json | jq -r '.[0].state.network.eth0.addresses[] | select(.family=="inet") | .address' | head -n 1)

# Run full test suite
pytest

# Run with coverage report
pytest --cov=. --cov-report=html

# Run specific tests
pytest gamedays/tests/test_models.py::TestSchedule -v
```

**Critical Note:** Backend tests require a MariaDB instance in LXC. Do NOT assume it's unavailable without checking with `./container/spinup_test_db.sh`.

### Frontend Testing
Frontend tests run independently with **no external database required**:
```bash
# From app directory (e.g., gameday_designer/)
npm run test:run
```

### Code Quality (CI Blocks Merge on Violations)
- **Backend**: `black .` (code formatting) — no linting errors
- **Frontend**: `npm run eslint` (ZERO errors) — critical rules enforced:
  - ❌ No `as any` type assertions (use `ReturnType<typeof fn>` or explicit types)
  - ❌ No deprecated methods (`.substr()` → `.slice()`)
  - ❌ No `Math.random()` for security-sensitive values (use `crypto.getRandomValues()`)
  - ❌ No unused imports or variables

### Verification Checklist
Before marking a task complete (reviewers: see [.claude/skills/reviewing-prs/SKILL.md](.claude/skills/reviewing-prs/SKILL.md)):
1. ✅ Write tests first (TDD: RED → GREEN → REFACTOR)
2. ✅ All backend tests pass: `pytest`
3. ✅ All frontend tests pass: `npm run test:run` (in each app)
4. ✅ Format backend code: `black .` (CI enforces `uv run black --check .`; linked worktrees: `.venv/bin/python -m black --check .`)
5. ✅ Lint frontend: `npm run eslint` (ZERO errors)
6. ✅ Scoped CI coverage passes: `python3 scripts/check_scope_coverage.py` (update `.circleci/scope-mapping.txt`/`scope-exclude.txt` when adding files or CI rules — see [Scoped CI](docs/topics/deployment/scoped-ci.md))
7. ✅ Dependency boundary passes: `python3 scripts/check_app_boundaries.py --root .` (`gamedays` must not import its consumer apps; the allowlist may only shrink — see [Phase 0 plan](docs/topics/planning/history/2026-11-25-phase0-plan.md))
7a. ✅ App layer contracts pass: `pip install import-linter==2.17 && lint-imports` (contracts in `.importlinter`: `league_manager` is the composition root no app imports, `core` is the kernel that imports no app, and only `gamedays` <-> `gameevents` may import each other; static imports only, so do not route a cross-app edge through `import_module`)
8. ✅ Branch coverage of changed functions passes: `python3 scripts/check_branch_coverage.py --coverage coverage.json --base origin/master --shard <shard>` (100% of branches in every created, changed or moved function; pragmas need an inline reason — see [Phase 1 plan](docs/topics/planning/history/2026-11-25-phase1-plan.md))
8a. ✅ Frontend branch coverage of the JS/TS branches the diff introduced or changed passes (moved code, detected by git's moved-line detection, counts as unchanged): `python3 scripts/check_frontend_branch_coverage.py --coverage <app>/coverage/coverage-final.json --base origin/master --shard <shard>` (vitest v8 JSON; the `ls-client` package itself uses 100% vitest thresholds — see [Phase 4 plan](docs/topics/planning/history/2026-11-25-phase4-plan.md))
8b. ✅ Query assertions on changed DB-touching tests pass: `python3 scripts/check_query_assertions.py --base origin/master` (diff-scoped; add `assertNumQueries`/`django_assert_num_queries`/`assert_num_queries`, or a reviewed `# query-assertion-exempt: <reason>` / `@pytest.mark.query_assertion_exempt("<reason>")` — see [Phase 5 plan](docs/topics/planning/history/2026-11-25-phase5-plan.md))
8c. ✅ Source size budget passes: `python3 scripts/check_source_size_budget.py --base origin/master` (new source files ≤ 900 lines; changed files must not newly cross 900; every file above 900 is listed in `scripts/source_size_allowlist.txt` and may not grow; the list may only shrink, so delete an entry once its file is ≤ 900 lines)
8d. ✅ Complexity budget passes: `pip install radon==6.0.1 && python3 scripts/check_complexity_budget.py --base origin/master` (no changed Python function may newly reach radon grade E; one already at E may not get more complex; a function moved verbatim keeps its base score)
8e. ✅ Props budget passes in the designer and scorecard_v2: `node scripts/check_props_budget.mjs --app <gameday_designer|scorecard_v2> --base origin/master` (no changed `*Props` type over 25 top-level members; grandfathered types are in `scripts/props_budget_allowlist.txt`, may not grow, and the list may only shrink)
8f. ✅ Frontend boundary rules are present: `python3 scripts/check_frontend_boundaries.py --base origin/master` (in the designer and scorecard_v2, `src/components/**` may not import `src/api/*` at runtime (type imports are fine); files that still do are listed in `<app>/eslint.api-imports.allowlist.txt`, which may only shrink)
8g. ✅ Event names come from the vocabulary: `python3 scripts/check_event_literals.py` (tree-wide, untracked files included: no string literal in Python, JS/TS or Django templates equal to an event wire name or label from `gameevents/sport/*.json` outside the vocabulary modules, the sport JSON, tests and migrations; a new event in the sport JSON can flag files the change does not touch; read `gameevents.service.vocabulary` or ls-client's `WIRE`/`LABEL`/`wireOf`/`labelOf`; a literal that is not the event takes `event-literal: allow -- <reason>` — see [ADR 0030](docs/topics/architecture/adr/0030-shared-api-contract-and-event-vocabulary.md))
8h. ✅ No hand-written API types: ESLint's `noHandWrittenApiTypes()` (from `packages/ls-client/eslint/apiTypes.mjs`, in every TypeScript app) rejects an `interface` or object `type` under a generated API type name; alias or `Pick<>` the ls-client type, and record a differing payload as a contract finding
8i. ✅ The shared contract is fresh: `uv run python scripts/check_openapi_schema.py` (schema; linked worktrees: `.venv/bin/python scripts/check_openapi_schema.py`), `python3 scripts/check_generated_types.py` (ls-client API types) and `python3 scripts/check_generated_vocabulary.py` (ls-client event vocabulary); regenerate with `--update` and commit the result
9. ✅ Verify on staging: `./container/deploy.sh stage`, then test at [stage.leaguesphere.app](https://stage.leaguesphere.app)

---

## 🚀 Development Workflow

### 1. Test-Driven Development (Mandatory)
All features and bugfixes MUST follow the RED → GREEN → REFACTOR cycle:
1. Write failing test that captures the requirement
2. Implement code to pass the test
3. Refactor for clarity and maintainability
4. Verify full test suite passes

### 2. Git & Branching Protocol
- Create a feature branch; never commit directly to `master`
- Use conventional commits: `feat:`, `fix:`, `refactor:`, etc.
- **Sign every commit** with `git commit -s`: the DCO workflow
  (`.github/workflows/dco.yaml`) rejects a PR whose commits carry no
  `Signed-off-by` trailer. Forgot it? `git rebase --signoff master`, then
  `git push --force-with-lease` — no re-review needed. The rule is
  [CONTRIBUTING.md](CONTRIBUTING.md)'s.
- Create PR via: `gh pr create --repo dachrisch/leaguesphere --base master --title "..." --body "..."`
- Require ≥90% patch coverage
- See **[Contributor Guide § Git & Branching](docs/topics/guides/contributor-guide.md#-core-development-workflow)** for release and versioning details

### 3. Staging Validation
All changes MUST be tested on [stage.leaguesphere.app](https://stage.leaguesphere.app) before merging to master.

---

## ⚠️ Deployment Safety (Mandatory Policy)

**CRITICAL: ZERO TOLERANCE FOR MANUAL PRODUCTION EDITS**

❌ FORBIDDEN:
- Manual file edits on production servers (SSH + vi/nano)
- Direct configuration changes without Ansible automation
- Hotfixes bypassing proper automation workflow
- Skipping test environment validation

✅ REQUIRED WORKFLOW:
1. Develop via Ansible playbooks/scripts (never manual edits)
2. Test on test server (`servyy-test.lxd`) first
3. Only after successful test deployment, deploy to production
4. Verify results and document changes

Refer to **[Infrastructure Policy](docs/topics/deployment/infrastructure-policy.md)** for complete deployment protocols.

---

## 📖 Documentation Standards

All documentation lives in `/docs/topics/` organized by topic. Before creating or modifying documentation:

1. **Check the [Documentation Guidelines](docs/DOCUMENTATION.md)** — Detailed rules for where each type of doc belongs
2. **Follow the directory structure** — Architecture, Guides, Features, Deployment, Testing, Troubleshooting, Planning
3. **Link from the index** — Update the parent topic README.md when adding a new doc
4. **Remove old versions** — Don't leave outdated docs scattered around

See [docs/DOCUMENTATION.md](docs/DOCUMENTATION.md) for the complete guide.

---

## 🔑 Special Configuration Requirements

### Database Initialization: Placeholder Teams (Critical)
The test database MUST include specific placeholder teams referenced by schedule JSON files. These are created automatically during `spinup_test_db.sh --fresh`:

- **Playoff Placeholders**: P3 Gruppe 1/2, P2 Gruppe 1/2/3, P1 Gruppe 1/2/3, P4 Gruppe 1/2
- **Match Outcomes**: Gewinner HF1/2, Verlierer HF1/2, Gewinner P3, Verlierer P3, etc.
- **Playoff Rankings**: Bester/Schlechtester P1/P2, Zweitbester P1/P2, etc.

If you see `Team.DoesNotExist: Team matching query does not exist`, run: `./container/spinup_test_db.sh --fresh`

See `gamedays/tests/setup_factories/db_setup.py::DBSetup.create_playoff_placeholder_teams()` for the complete list.

---

## 📚 Central Authority

For detailed protocols and standards, refer to:
- **[Contributor Guide](docs/topics/guides/contributor-guide.md)**: Build, test, code style, and safety guidelines (primary reference)
- **[Architecture Overview](docs/topics/architecture/architecture-overview.md)**: System design and tech stack decisions
- **[Coding Standards](docs/topics/guides/coding-standards.md)**: Python, TypeScript, and CSS conventions. For UI work also follow the **[UI Button Patterns](docs/topics/guides/ui-button-patterns.md)** (primary CTA full width, cancel `btn-outline-danger`, but `btn-outline-secondary` next to a destructive submit).
- **[Infrastructure Policy](docs/topics/deployment/infrastructure-policy.md)**: Deployment safety and Ansible rules
- **[Setup Guide](docs/topics/guides/setup-guide.md)**: Local environment configuration

**Deployment Environments:**
- **Prod / Stage / Demo / Test reference**: see `container/docs/leaguesphere-environments.md` in the separate `container` infrastructure repo (not in this checkout) — environment matrix, per-env setup commands, log/metric locations, and the "investigate-on-prod / reproduce-with-prod-data" (`ls_db_sync`) workflows. `ls_db_sync` clones prod into the **stage stack**, which can run on `lehel.xyz` (`./servyy.sh`) *or* on `servyy-test.lxd` (`./servyy-test.sh`) for an isolated copy. `spinup_test_db.sh` is the separate synthetic-fixture DB for the pytest suite.

**Recent Implementation Work:**
- **[Load Testing Infrastructure](history/2026-05-31_load-testing-infrastructure.md)** — k6 load tests, Prometheus metrics pipeline, Grafana dashboard setup

**Documentation Structure (`docs/` directory):**
- `docs/topics/`: canonical topic tree — architecture (incl. ADRs), guides, features, deployment, testing, troubleshooting, planning (`current/` + `history/`)

---

## 🤖 Delegated Agent Workflow

### When Delegating to Agents
This project defines specialized agents for different tasks. Use them when appropriate:
- **TDD Engineer**: For test-driven feature development
- **Architecture Designer**: For system design and technical approaches
- **QA Verification Engineer**: For comprehensive quality checks before merging
- **Git Commit Manager**: For commits and PR creation with proper formatting
- **Documentation Specialist**: For creating/updating technical documentation

### Default Behavior
1. **Research First**: Map the codebase and validate assumptions before proposing changes
2. **Test-Driven**: Write tests before implementation code
3. **Verify Thoroughly**: Run full test suite and linting before reporting completion
4. **No Hotfixes**: Always use proper automation workflows — no manual production edits
