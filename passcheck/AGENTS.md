# passcheck/ — AGENTS.md

> Module guide. This folder is **hybrid**: a Django app *and* its React app live here together.
> For repo-wide commands, testing setup, and deployment policy see the [root AGENTS.md](../AGENTS.md).

## Purpose
**Player eligibility verification ("passcheck")** on gamedays — digital player-list checks that
enforce relegation rules, gameday participation limits, and transfer constraints before a player
may play.

## Role in the system
Owns **eligibility verification**: `PasscheckVerification`, `EligibilityRule`, `TeamRelationship`,
the rules engine and the on-site React app.

The roster **data** belongs to [roster](../roster/AGENTS.md) since Phase R2: verification reads it
through `core.roster_port` (registered by `RosterConfig.ready()`), never by import — the two apps
are siblings in `.importlinter`. This app's `Player`, `Playerlist`, `PlayerlistGameday` and
`PlayerlistTransfer` are a **frozen rollback snapshot** during the alpha: no new writes, no schema
changes, dropped in Phase C after the owner's sign-off (see
[cutover](../docs/topics/features/roster-management/cutover.md)).

---

## Backend (Django)

### Key models (`models.py`)
`PasscheckVerification` (+ `EmptyPasscheckVerification` null-object), `TeamRelationship`,
`EligibilityRule` — passcheck's own data. `Player`, `Playerlist`, `PlayerlistGameday`,
`PlayerlistTransfer` — frozen copies of roster's tables (read only by the alpha rollback and the
parity harness).

### Service layer (`service/`)
- `eligibility_validation.py` — **the core rules engine**; change eligibility logic here.
- `passcheck_service.py` — verification orchestration. `_roster_rows` reads `core.roster_port` and
  falls back to the frozen tables only when the port is unwired (the alpha rollback), with a
  logged warning.
- `roster_authz.py` — `passcheck_run_allowed` (the roster side moved to `roster.service`).
- `request_api_service.py` — external calls.

### API & routes
- `api/` (`views.py`, `serializers.py`, `urls.py`) — the verification API the React app calls.
- `urls.py`: the app home, the team picker, the "no team" page, and **302 redirects** for every
  old `/passcheck/team|player/…` management path (302, not 301: the alpha rollback must stay
  possible).

---

## Frontend (React — TypeScript)
- Entry: `src/index.tsx` → `src/App.tsx`. TypeScript + **Context/hooks** state
  (`src/context/`, `src/hooks/`) — no Redux.
- `src/components/`, `src/common/`, `src/utils/`, `src/trackEvent.ts` (one-line
  switch to the shared `ls-client` analytics helper; `trackEvent.legacy.ts`
  keeps the original body).
- Built with Vite (`vite.config.mts`) into `static/` for Django `collectstatic`.

---

## Conventions & gotchas
- Access is **strictly permissioned** — only authorized personnel may run checks; keep auth
  guards intact on new endpoints/screens.
- **Never import `roster`** here (and `roster` never imports this app): read roster data through
  `core.roster_port`, write participation through `roster_port.set_gameday_selection`.
  `lint-imports` blocks the import; `roster/tests/test_consumer_audit.py` blocks a read of the
  frozen tables from anywhere else.
- Eligibility is rules-driven via `EligibilityRule` + `eligibility_validation.py`; don't inline
  rule checks in views or components.
- `Empty*` classes are null-objects — return them instead of `None`.

## Tests
```bash
cd leaguesphere && pytest passcheck          # backend (needs LXC test DB)
cd leaguesphere/passcheck && npm run test:run # frontend
cd leaguesphere/passcheck && npm run eslint   # ZERO errors — CI blocks merge
```


## Verify

`npm run verify` runs `test:coverage`, eslint, typecheck/build where declared, and the
Phase 4 diff-scoped frontend branch gate for this app.

## CI scope (scoped CI)

Changes here run: **python-designer backend shard (pytest passcheck/tests/) + passcheck_js frontend job (npm --prefix passcheck/).** Scoping details: [Scoped CI](../docs/topics/deployment/scoped-ci.md).
