# LeagueSphere Contributor Guide

Welcome! This guide is the **central source of truth** for all contributors, developers, and autonomous agents working on LeagueSphere.

## 📁 Essential Documentation

- **[System Architecture](../architecture/architecture-overview.md)**: High-level overview of the backend and frontend stack.
- **[Coding Standards](coding-standards.md)**: Rules for Python, TypeScript, and CSS.
- **[Infrastructure Policy](../deployment/infrastructure-policy.md)**: Mandatory deployment and server management protocols.
- **[Setup Guide](setup-guide.md)**: Instructions for local development environment configuration.

## 📂 Project Structure Overview

- `accounts/`: User authentication and token management.
- `gamedays/`: Core tournament and scheduling logic.
- `gameday_designer/`: Visual scheduling tool (React).
- `passcheck/`: Player eligibility verification (React).
- `liveticker/`: Real-time fan updates (React).
- `scorecard/`: On-field results entry (React).
- `container/`: Infrastructure, Dockerfiles, and deployment scripts.

Refer to the **[Project README](../../../README.md)** for a full directory list.

## 🏗 Build, Lint & Test Commands

### Backend (Python/Django)
- **Install Dependencies**: `uv sync --extra test`
- **Database Migrations**: `python manage.py migrate`
- **Format/Lint**: `black .`
- **Run All Tests**:
  ```bash
  # Requires LXC test DB
  ./container/spinup_test_db.sh
  export MYSQL_HOST=$(lxc list servyy-test --format json | jq -r '.[0].state.network.eth0.addresses[] | select(.family=="inet") | .address' | head -n 1)
  pytest
  ```

### Frontend (React/TypeScript)
*Commands for any app (e.g., `passcheck/`, `gameday_designer/`)*:
- **Install**: `npm install`
- **Build**: `npm run build`
- **Run Tests**: `npm run test:run`
- **Lint**: `npm run eslint`

## ✅ Code Quality Requirements (MANDATORY)

**All code MUST meet these requirements before pushing to remote:**

| Requirement | Backend | Frontend | Enforcement |
|---|---|---|---|
| **Tests** | ✅ pytest | ✅ vitest | CI blocks merge without tests |
| **Code Format** | ✅ `black .` | ⚠️ Optional | Manual review |
| **Linting** | ⚠️ Optional | ✅ `npm run eslint` (ZERO errors) | **CI BLOCKS MERGE** on any error |
| **Type Safety** | Type hints | No `any` types | **CI BLOCKS MERGE** on violations |
| **Security** | Input validation | Secure randomness | Code review enforcement |
| **Branch coverage** | ✅ 100% of changed functions | ✅ 100% of changed functions | CI diff-scoped gates |
| **Query assertions** | ✅ changed DB-touching tests | — | CI diff-scoped gate (`check_query_assertions.py`) |
| **One-command verify** | — | ✅ `npm run verify` | Local pre-push check |

See **[Coding Standards](coding-standards.md)** for detailed rules, examples, and linting requirements.

## 🎨 Core Development Workflow

### 1. Test-Driven Development (TDD)
We strictly follow the **RED -> GREEN -> REFACTOR** cycle. All code changes MUST be accompanied by relevant tests.

### 2. Git & Branching Protocol
- **No Direct Commits to Master**: Always use a feature branch.
- **Conventional Commits**: Format messages as `feat:`, `fix:`, `refactor:`, etc.
- **Signed Commits (DCO)**: Every commit needs a `Signed-off-by` trailer, so commit with `git commit -s`. The DCO workflow (`.github/workflows/dco.yaml`) rejects a PR without it. On an existing branch: `git rebase --signoff master` and `git push --force-with-lease`. The full rule is in [CONTRIBUTING.md](../../../CONTRIBUTING.md).
- **Pull Requests (PR)**:
  - Create PRs in **origin** (`dachrisch/leaguesphere`).
  - Use `gh pr create --repo dachrisch/leaguesphere --base master --title "..." --body "..."` for non-interactive creation.
  - At least **90% patch coverage** is required for PRs.

### 3. Verification & Completion — MANDATORY CHECKS
Before reporting a task as finished, you MUST pass all of the following:

1.  **Run Full Test Suite**: Ensure ALL tests (backend & frontend) are green.
    ```bash
    # Backend
    pytest
    
    # Frontend (in each app directory)
    npm run test:run
    ```

2.  **Code Quality & Linting**: Pass all checks before pushing.
    - **Backend**: `black .` — Code MUST be black-formatted
    - **Frontend**: `npm run eslint` — Code MUST pass ESLint with ZERO errors
    - **Details**: See **[Coding Standards § Linting Standards](coding-standards.md#-linting-standards)** for all enforced rules and examples

3.  **Scoped CI coverage**: If you add files or change path→job rules, update
    `.circleci/scope-mapping.txt` / `.circleci/scope-exclude.txt` and verify
    `python3 scripts/check_scope_coverage.py` passes. See
    **[Scoped CI](../deployment/scoped-ci.md)**.

4.  **Staging Validation**: Verify the fix on [stage.leaguesphere.app](https://stage.leaguesphere.app).

5.  **Production Approval**: Manually approve the `hold_production` job in the CircleCI dashboard to complete the deployment.

## Internationalization

LeagueSphere uses German (`de`) as the source language and English (`en`) as its first
translation target. The backend catalog is the single project catalog at `locale/`:
`locale/de/LC_MESSAGES/django.po` and `locale/en/LC_MESSAGES/django.po`. Frontend
applications using `packages/ls-i18n` keep namespace JSON catalogs at
`<app>/src/i18n/locales/<language>/<namespace>.json`. The architecture, language-state
rules, visibility gates, event-label convention, and never-translate list are recorded
in [ADR 0032](../architecture/adr/0032-i18n-strategy.md).

### Add a backend string

Use Django gettext for user-visible static copy, preserving the existing German wording
when extracting it:

- Use `gettext_lazy` for strings evaluated at import time, such as model/form labels,
  serializer text, and choices. It is commonly aliased as `_`:

  ```python
  from django.utils.translation import gettext_lazy as _

  class ExampleForm(forms.Form):
      name = forms.CharField(label=_("Name"))
  ```

- Use `format_lazy()` when composing translated fragments instead of formatting a
  lazy string eagerly (an f-string or `%` on a lazy string evaluates it at import time).
- Use `gettext` for request-time strings, such as view messages:

  ```python
  from django.contrib import messages
  from django.utils.translation import gettext as _

  messages.success(request, _("Änderungen gespeichert"))
  ```

- In templates, load the tag library and wrap plain text with `{% translate %}` or
  variable/plural text with `{% blocktranslate %}`:

  ```django
  {% load i18n %}
  {% translate "Speichern" %}
  {% blocktranslate trimmed with name=team.name %}Team {{ name }} gespeichert{% endblocktranslate %}
  ```

- For strings needed in inline JavaScript, construct a translated mapping in the view
  or template context and serialize it with `{{ i18n_strings|json_script:"i18n-strings" }}`.
  Read the JSON from that element in JavaScript; do not put Django translation tags
  inside a script block.

Run extraction and compile the catalogs from the repository root:

```bash
python manage.py makemessages -l de -l en \
  --ignore=node_modules --ignore=.venv --ignore=.install \
  --ignore=htmlcov --ignore=coverage --ignore='*/coverage/*'
python manage.py compilemessages
```

Review the `.po` changes: German is the source, English translations are added to the
English catalog, and there must be no fuzzy entries. The same `locale/` files are shared
across apps, so coordinate catalog edits rather than editing them concurrently.

### Add a frontend string

Use `ls-i18n` and the namespace appropriate to the string (`common`, `ui`, `domain`,
`validation`, `modal`, or `error`). Add the German source value and corresponding English
value in the app's matching namespace JSON file, then use the semantic key in the
component:

```tsx
import { useTypedTranslation } from 'ls-i18n'

function AddFieldButton() {
  const { t } = useTypedTranslation('ui')
  return <button>{t('button.addField')}</button>
}
```

Use named interpolation placeholders (for example, `t('welcome', { name })`) and
standard i18next plural keys (`_one`/`_other`). Dynamic event labels use the prescribed
`t('event.' + code, labelOf(code))` call shape: the German vocabulary label is the
fallback so a missing translation displays German instead of the raw key. Task 4.0 adds
the `eventLabelKey(code)` helper to construct the key. Check that every generated event
code has a label in both language catalogs before enabling English; event wire values
remain unchanged and untranslated.

After the frontend extraction and parity tooling from Phase 3.1 is present, run each
app's scripts after changing strings:

```bash
npm --prefix <app> run i18n:extract
npm --prefix <app> run i18n:check
```

Extraction updates the locale JSON catalogs from source usage. For a direct parity
check, run `npm --prefix packages/ls-i18n run check:parity -- --app <app-dir>`.
These checks verify that the German and English key sets match; resolve missing entries
before exposing English for that surface. To validate the shared package itself, run
`npm --prefix packages/ls-i18n run test:coverage` and
`npm --prefix packages/ls-i18n run eslint`. Apps using the sibling `file:` package must
also have Vite/Vitest `resolve.dedupe` configured for `react`, `react-dom`, `i18next`,
`react-i18next`, and `i18next-browser-languagedetector`.

### Do not translate

Translate user-visible static copy only. Do not translate log messages, exception class
names, database values, API field names, event wire names, URLs, or user-entered data
(including team, league, and gameday names). Keep machine-facing identifiers stable;
translate event display labels using their stable generated code. Extraction alone must
not expose English or change existing language-selector/detection behavior. English is
enabled per surface only after its catalogs pass parity and the reachable backend copy
is translated; until Phase 5, keep new language selectors and public English exposure off.

## 🛠 Maintenance

### Version Management (Automated via release-please)
LeagueSphere uses **release-please** for fully automated semantic versioning. **You don't need to manually manage versions** — just merge your PR with conventional commits.

**Conventional Commits** trigger automatic version bumps:
- `fix:` → Patch bump (e.g., 3.21.0 → 3.21.1)
- `feat:` → Minor bump (e.g., 3.21.0 → 3.22.0)
- `BREAKING CHANGE:` in commit body → Major bump (e.g., 3.21.0 → 4.0.0)

**Standard Release Process** (most common):
1. **Merge PR** to master with conventional commits
2. **release-please** automatically creates a release PR with version bump + changelog
3. **Auto-merge or manual merge** depending on release type:
   - Patch releases: Auto-merge (no action needed)
   - Minor/major: Manual merge required (for safety)
4. **Finalize job** syncs versions across all files:
   - `pyproject.toml`, `league_manager/__init__.py`
   - All `package.json` files (frontend apps)
   - `uv.lock`
5. **CircleCI deployment** proceeds to `hold_production` awaiting manual approval

**Optional: Manual/Staging Release** (for RC testing):
```bash
# Create release candidate from your feature branch
./container/deploy.sh stage minor          # 3.21.0 → 3.22.0-rc.1

# Test on staging.leaguesphere.app; the workflow opens the PR to master
```

**⚠️ Important**: 
- Do NOT manually edit version files — they are automatically synchronized
- The finalize job automatically handles version sync after PR merge
- **Reset staging versions before merge**: `container/deploy.sh stage` bumps version files to `-rc.N` on your feature branch. Reset them to the master state (`git checkout origin/master -- pyproject.toml league_manager/__init__.py "*/package.json" uv.lock`) before merging — squash-merging `-rc` versions contaminates master and breaks release-please versioning.
- **Never merge the release-please branch into a feature branch** — only release-please may change `.release-please-manifest.json` and `CHANGELOG.md`.
- CI enforces this via `check_version_sequence` (branch pipelines) alongside `check_release_sequence` (tag pipelines): manifest downgrades, desynced version files, and `-rc`/`+demo` versions on release-please/master are blocked.

### Feature Documentation
- Document progress in `docs/topics/planning/current/` for in-progress features
- Move completed plans to `docs/topics/planning/history/` after release
- Include problem statement, solution approach, and test results
