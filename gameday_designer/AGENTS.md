# gameday_designer/ — AGENTS.md

> Module guide. This folder is **hybrid**: a Django app *and* its React app live here together.
> For repo-wide commands, testing setup, and deployment policy see the [root AGENTS.md](../AGENTS.md).
> Detailed feature notes also exist in `docs/topics/features/gameday-designer/implementation/GEMINI.md`.

## Purpose
A tool for building, validating, and applying tournament **schedule templates**. Users wire up a
bracket (Field > Stage > Game) with winner/loser/rank progression paths, then apply it to generate
real gamedays.

## Role in the system
Produces schedules that become `Gameday`/`Gameinfo` records in [gamedays](../gamedays/AGENTS.md)
(`gameday_designer/service/canvas_*` and `gamedays/service/schedule_resolution_service.py` handle the canvas + bracket
resolution). Applying a template is the write path into the core scheduling model.

---

## Backend (Django)

### Key models (`models.py`)
`ScheduleTemplate`, `TemplateSlot`, `TemplateUpdateRule`, `TemplateUpdateRuleTeam`,
`TemplateApplication`.

### Service layer (`service/`)
- `template_application_service.py` — applies a template to create a gameday (the write path).
- `template_validation_service.py` — validates a template before application.
- `time_service.py` — slot/time calculations.
- `officials_planner.py` — referee assignment rules (no double-booking, unambiguous references in
  playoffs, valid officials are kept); `auto_assign_officials_service.py` feeds it the canvas.
  `src/utils/refAssignment.ts` is its browser twin for new templates, where an official named in the
  template's `progressionMapping` wins: change both together.

### API & routes (`urls.py` / `app_urls.py`)
`''`, `config/`, `teams/`, `teams/bulk/`, `gamedays/<int:gameday_id>/league-teams/`.
Serializers in `serializers.py`; `permissions.py` guards access; `management/` has commands.

`views.py` is the import surface only: the views live in `views_templates.py`
(template CRUD + custom actions, teams, config) and `views_swiss.py` (the five
Swiss endpoints, with one shared `_flatten_errors`). The bodies behind the
`apply` / `clone` / `validate` / `preview` / `save_from_designer` / `usage`
actions are in `service/template_actions.py`; the actions are thin adapters.

---

## Frontend (React — TypeScript)
- Entry: `src/index.tsx` → `src/App.tsx`. The bracket editor is a **list/table UI**
  (`ListDesignerApp.tsx` → `ListCanvas.tsx` → `list/FieldSection.tsx` → `list/StageSection.tsx` →
  `list/GameTable.tsx`, nested Bootstrap cards/tables) — **not** a React Flow canvas; there is no
  `reactflow`/`@xyflow/react` dependency. The domain model still speaks in node/edge terms
  (`FlowNode`/`FlowEdge` in `src/types/flowchart.ts`, replacing what were originally React Flow
  types) because the graph shape (Field > Stage > Game, winner/loser/rank wiring) is still exactly
  a graph — only the rendering changed.
- `src/api/` (backend calls), `src/context/` + `src/hooks/` (state — no Redux),
  `src/components/`, `src/types/`, `src/i18n/` (localized), `src/utils/`, and
  `src/trackEvent.ts` (one-line switch to the shared `ls-client` analytics
  helper; `trackEvent.legacy.ts` keeps the original body).
- Components do not import `src/api/*`. They reach the backend through the `use<Area>Actions`
  seam hooks in `src/hooks/api/` (`useDesignerActions`, `useDashboardActions`,
  `useTemplateLibraryActions`, ...). Each hook returns an injected api or a live object that
  forwards to `src/api/*` at call time; component tests mock the hook, not the api module.
- **Header**: the page extends `base.html`, so the Django site header is the only app bar (brand,
  search, help, account, DE/EN switcher). `src/components/layout/AppHeader.tsx` renders only the
  designer toolbar below it (`data-testid="app-toolbar"`: back, title, onboarding replay,
  templates, FlowToolbar). Do not add brand or language controls here;
  `league_manager/tests/test_single_app_bar.py` guards it. `src/i18n/config.ts` takes the language
  from the server-rendered `<html lang>`.
- **Colours** come from the shared theme (`league_manager/css/brand.css`): use Bootstrap
  tokens (`var(--bs-primary)`, `var(--bs-border-color)`, ...), or `var(--ls-*, <fallback>)`
  where Bootstrap has none, because the Vite dev page loads no `brand.css`. Hex values stay only
  where the colour is data (team, group, field and stage colours, colour inputs). Filter and
  choice buttons carry `aria-pressed`; the theme paints the chosen one navy.
- Built with Vite (`vite.config.mts`) into `static/`.

### Expert Mode / Progression Inspector
An opt-in, advanced view for inspecting how the current graph *would* resolve if played to
completion, plus non-blocking correctness findings (dangling references, unreachable placeholders,
unresolved cycles, undecided ties, reference/edge mismatches, ambiguous — fully tied — standings).
Deliberately kept separate from the always-on `useFlowValidation`/`FlowValidationResult` system:
- **Finding messages**: every `ProgressionFinding` `progressionSimulator.ts` produces sets both
  `messageKey`/`messageParams` (for translation) and a plain-English `message`. Only the former
  should ever reach a real user — `message` is a dev-only fallback for ad-hoc/test-constructed
  findings; `getProgressionFindingMessage()` in `utils/progressionMessages.ts` (shared by
  `ProgressionInspectorPanel.tsx` and `GameTable.tsx` — don't reimplement it per call site) logs a
  warning if it ever has to fall back to `message`, since that means a finding was built without a
  `messageKey`.
- **Toggle**: `expertMode` in `GamedayContext.tsx`, backed by `useExpertMode.ts`
  (`localStorage`, key `gd_expert_mode`) — **per-user, local-only, off by default**. It is never
  sent to the backend and never appears in the saved `FlowState`.
- **Engine**: `src/utils/progressionSimulator.ts` (`simulateProgression`) — a topological-fixpoint
  simulator over `winner`/`loser`/`rank`/`groupRank` `TeamReference`s, distinguishing
  `basis: 'actual'` (already happened) from `basis: 'projected'` (hypothetical, e.g. "if the home
  team wins"). Its stage-standings tiebreak (win points, then point diff, then points-for) is
  copied from `gameday_designer/service/canvas_progression_service.py::_compute_stage_standings` — keep
  the two in sync if that backend logic changes.
- **Hook**: `useProgressionInspection.ts`, wired into `useDesignerController.ts` as a value fully
  separate from `validation` (different return type, never merged) — this is what makes the
  "never blocks saving" guarantee structural rather than a convention to remember.
- **UI**: a toolbar switch (`FlowToolbar.tsx`), a per-row indicator in `GameTable.tsx`, and the
  `ProgressionInspectorPanel.tsx` summary panel (mounted only when `expertMode` is true — it
  doesn't render at all when off).
- **Do not** attach simulation output to `node.data` — `GameNodeData.resolvedHomeTeam`/
  `resolvedAwayTeam` look like a precedent for that, but they're a pre-existing quirk: despite
  being commented "non-persisted", they actually round-trip through `exportState()`/`saveData`
  into the shared, saved `FlowState`. Expert Mode's simulation must stay in separate client-only
  state (the `progressionByGameId` map) specifically so it can never leak into another
  collaborator's session.

---

## Conventions & gotchas
- Hierarchy is always **Field > Stage > Game** — keep new features consistent with it.
- Progression (winner/loser paths) resolves against **placeholder teams** — templates reference
  placeholders that must exist in the DB (see root AGENTS.md § placeholder teams).
- Generated names: templates, edges and referee assignment use fixed names ('SF1', '3rd Place').
  `src/utils/tournamentNames.ts` translates them once, on import. A name that decides a place must
  also be known to `gamedays/service/designer_table_rules.py`, or the final table misses it.
- Placeholder/mock teams are created only through
  `gamedays.service.placeholder_team.get_or_create_placeholder_team` (re-exported here), which links new rows to the shared
  `dummy` club (never a standalone club).
- Always run `template_validation_service` logic before application; don't bypass validation.
- The dashboard can be opened with `?season=<id>&league=<id>` (e.g. from the home page's
  season rollover). `handleCreateGameday` uses those ids when they exist. Without a league it takes
  the first one of the season (`season_ids` of `/api/leagues/`), otherwise the first entry — keep that contract when changing the create flow.

## Tests
```bash
cd leaguesphere && pytest gameday_designer          # backend (needs LXC test DB)
cd leaguesphere/gameday_designer && npm run test:run # frontend
cd leaguesphere/gameday_designer && npm run eslint   # ZERO errors — CI blocks merge
```


## Verify

`npm run verify` runs `test:coverage`, eslint, typecheck/build where declared, and the
Phase 4 diff-scoped frontend branch gate for this app.

## CI scope (scoped CI)

Changes here run: **python-designer backend shard (pytest gameday_designer/tests/) + gameday_designer_js frontend job (npm --prefix gameday_designer/) + e2e.** Scoping details: [Scoped CI](../docs/topics/deployment/scoped-ci.md).

## i18n

- Frontend copy lives in `src/i18n/locales/{de,en}/<namespace>.json` (ls-i18n). German is
  the source language and the fallback; keep English filled and run
  `npm run i18n:check` (also part of `npm run verify`).
- Components read `t("ui:…")` from `useTranslation()`; tests keep the German default and
  an English test switches the language explicitly.
- Conventions: [ADR 0032](../docs/topics/architecture/adr/0032-i18n-strategy.md) and
  [ADR 0033](../docs/topics/architecture/adr/0033-i18n-catalog-keys.md).
