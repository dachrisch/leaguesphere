# passcheck/ — AGENTS.md

> Module guide. This folder is **hybrid**: a Django app *and* its React app live here together.
> For repo-wide commands, testing setup, and deployment policy see the [root AGENTS.md](../AGENTS.md).

## Purpose
**Player eligibility verification ("passcheck")** on gamedays — digital player-list checks that
enforce relegation rules, gameday participation limits, and transfer constraints before a player
may play.

## Role in the system
Owns eligibility data and rules, reading rosters from [teammanager](../teammanager/AGENTS.md) /
[gamedays](../gamedays/AGENTS.md). The React app is the on-site verification UI; it authenticates
with a Knox token from [accounts](../accounts/AGENTS.md) and calls this app's API.

---

## Backend (Django)

### Key models (`models.py`)
`Player`, `Playerlist` (with `left_on`/`left_reason` soft leave), `PlayerlistGameday`,
`PlayerlistTransfer`, `PlayerHistoryEntry` (append-only roster audit trail),
`PasscheckVerification` (+ `EmptyPasscheckVerification` null-object), `TeamRelationship`,
`EligibilityRule`.

### Service layer (`service/`)
- `eligibility_validation.py` — **the core rules engine**; change eligibility logic here.
- `passcheck_service.py` — verification orchestration.
- `transfer_service.py` — player transfer handling.
- `history_service.py` — `RosterHistoryService.record`, the only way to append a
  `PlayerHistoryEntry`; create/update/leave/reactivate call it inside `transaction.atomic()`.
- `roster_authz.py` — the authorization touchpoint for roster reads/edits, transfers and
  passcheck runs (`core.authz.decide` with the legacy check as the thunk; built off).
- `request_api_service.py`, `repositories/` — external calls + data access.

### API & routes
- `api/` (`views.py`, `serializers.py`, `urls.py`).
- `urls.py`: `''` (app home), `transfer/list/`, `team/<int:pk>/list/`,
  `team/<int:pk>/list/<int:season>/`, `player/create/`, `player/<int:pk>/update/`,
  `player/<int:pk>/leave/`, `player/<int:pk>/reactivate/`, `player/<int:pk>/history/`,
  `player/<int:pk>/transfer/`, `player/<int:pk>/games/`. The legacy
  `player/<int:pk>/delete/` stays routable but only redirects to the leave page — it never
  deletes.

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
- Access is **strictly permissioned** — only authorized personnel may run checks. Route new
  roster/transfer/passcheck permission checks through `service/roster_authz.py` (which calls
  `core.authz.decide`), not straight to `PermissionHelper`; keep the existing guards intact.
- Eligibility is rules-driven via `EligibilityRule` + `eligibility_validation.py`; don't inline
  rule checks in views or components.
- `Empty*` classes are null-objects — return them instead of `None`.
- Roster rows are **soft-deleted**: leaving sets `left_on` + `left_reason` and appends history;
  nothing is deleted. Reactivation clears the leave. Both are no-ops on a row already in that
  state, and every roster write is `transaction.atomic()` with its history entry.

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
