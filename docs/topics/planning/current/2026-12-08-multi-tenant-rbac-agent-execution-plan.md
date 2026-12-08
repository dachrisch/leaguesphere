# Multi-tenant RBAC: running the 52 PRs with parallel agents

| | |
|---|---|
| **Status** | Proposal, for Chris's approval. The tracking issue (§9) is filed only after approval |
| **Date** | 2026-12-08 |
| **Executes** | [Implementation plan v2](./2026-12-01-multi-tenant-rbac-implementation-plan.md) (52 PRs, R0–R7). This doc adds **no** scope: it says who builds which PR, in which order, and how the pieces meet. If the two disagree, the implementation plan wins |
| **Builds on** | The parallel-work rules of the [Phase 3b/8 plan](./2026-12-03-phase3b-phase8-parallel-plan.md) §2 (file ownership, shared-file protocol, stage queue), which worked for 16 streams |
| **Summary** | [The plan on one page](./2026-12-08-multi-tenant-rbac-overview.md) |

**In one paragraph.** One **coordinator** session (this RBAC session) owns the plan and never
writes product code. It spins up a **worker** session per **lane**: a chain of plan PRs that touch
the same files, so no two workers edit the same file at the same time. At most five workers run at
once. Each worker opens its PRs ready for review; the coordinator has every PR reviewed by an
independent agent, queues the equivalence runs, tells Chris the merge order and wakes the lanes
that a merge unblocks. Chris decides, merges and runs what needs production data. Nobody but Chris
merges.

---

## 1. Roles

| Who | Does | Never |
|---|---|---|
| **Chris** | Approves this plan; merges PRs bottom-up; answers decisions; runs the production pre-checks (plan §2.2) and the equivalence stage on request; sets rollout modes at the test weekend and the go-live | — |
| **Coordinator** (this session) | Spins up and briefs workers; keeps the ledger (§7); reviews every PR through an independent review agent; runs the stage queue; proposes merge order; rebases nothing itself but tells lanes when to; logs new decisions in the requirements' decision log | Writes product code; merges; touches production; decides a question that changes user behaviour |
| **Worker** (one per lane) | Builds its lane's PRs in order, on its own branches, editing only the files it owns; works review comments; rebases when told; registers each PR with the hub | Edits a file it does not own; merges; changes behaviour beyond the PR row's declared diffs; starts the next lane's PR |
| **Review agent** (spawned by the coordinator per PR) | Reads the PR diff against its plan row cold: correctness, the row's tests, declared diffs, file ownership | Edits the branch |
| **Hub** | Starts and closes sessions; wakes a session when its PR gets a review, a CI result or a merge | — |

The coordinator talks to workers by session message; a worker that needs a decision asks the
coordinator, never Chris directly, so that every decision is logged in one place.

## 2. Lanes

A lane is the unit of one worker. Its PRs are built in the listed order; consecutive PRs in a lane
form one `gh stack` when the later one needs the earlier one's code, otherwise each PR branches
from `origin/master`. **Owns** lists the paths only that lane may edit while it is open (plus new
files under them and their tests). The PR rows, files and tests are in
[plan §3](./2026-12-01-multi-tenant-rbac-implementation-plan.md#3-pr-sequence).

| Lane | PRs, in order | Owns (beyond its new files) | Starts when |
|---|---|---|---|
| **C** coordinator | R0-1 (docs, ADR stub) | `AGENTS.md`, `docs/topics/architecture/adr/` | at once |
| **L0** baseline | R0-6 | `scripts/equivalence/public_golden/`, the k6 baseline | at once; **merges first, on the pre-R0 commit** |
| **L1** live fixes | R0-2, R0-3, R0-5, R0-4 (four separate PRs) | `teammanager/views.py`, `gamedays/api/gameday_views.py`, `gamedays/api/urls.py`, `gamedays/views.py`, `passcheck/api/views.py`, `passcheck/views.py`, `passcheck/service/passcheck_service.py`, `scripts/check_tenancy_coverage.py`, `scripts/tenancy_matrix.txt` | R0-6 merged |
| **L2** kernel (critical path) | R1-1 → R1-2 → R1-4 → R1-3 → R1-8, then R2-5, then R3-1 | `core/authz/` (until L3 starts), `access/models/`, `access/actions.py`, `access/policy.py`, `access/predicates.py`, `access/migrations/` (until L11 starts), `gamedays/service/season.py`; for R2-5 the choke points it lists, **after L1 has merged** | R0-6 merged; R3-1 also after R1-5 |
| **L3** request and adapters | R1-7 → R1-5 → R1-6 | `core/authz/drf.py`, `core/authz/views.py`, `access/middleware.py`, `access/authentication.py`, `access/context_processors.py`, `access/templatetags/`, `league_manager/urls.py`, `league_manager/settings/base.py` | R1-3 merged |
| **L4** data model | R2-1 → R2-2 | `gamedays/models.py`, `officials/models.py`, `officials/identity.py` | R1 merged |
| **L5** identity and seed tools | R2-3 → R2-6 → R2-4 | `access/management/commands/` (`audit_identity_links`, `seed_roles`), `access/service/identity_matching.py`, the demo seed commands | R1 merged; R2-6 after R2-2 |
| **L6** frontend permissions | R6-1 → R6-2 | `packages/ls-client/src/permissions.ts`, `access/views/switch.py`, `league_manager/templates/includes/site_header.html` | R1-6 merged |
| **L7** gamedays | R3-2 → R3-3 → R5-1 → R6-3 | `gamedays/views.py`, `gamedays/api/gameday_views.py`, `gamedays/permissions.py`, `gamedays/season_rollover_views.py`, result views, `gamedays/templates/`, `gamedays/menu.py`, `journey/api/progress_views.py` | R2-5 merged; R6-3 after L9 and L6 |
| **L8** scoring | R3-4 → R6-5 | `gamedays/api/game_views.py`, `gamedays/api/game_device_views.py`, `gameevents/api/views.py`, `officials/api/views.py`, `scorecard_v2/` | R2-5 merged — **start first in wave 3**, it is the riskiest |
| **L9** officials | R3-6 → R3-7 → R5-3 | `officials/views.py`, `officials/import_views.py`, `officials/selfservice/`, `officials/api/serializers.py`, `officials/menu.py`, `core/serializer_utils.py`; for R5-3 also the private-template and journey queries | R2-5 merged; R5-3 after R3-8, R3-9 |
| **L10** passcheck and team managers | R3-5 → R5-2 → R4-4 | `passcheck/`, `teammanager/` | R2-5 merged; R4-4 after R3-4, R4-2 |
| **L11** designer and remaining gates | R3-8 → R3-9 → R6-4 | `gameday_designer/`, `matchreport/`, `journey/views.py`, `dbaccess/views.py`, `home/service/`, `league_manager/chat_agent/`, `league_manager/help/` | R2-5 merged |
| **L12** people | R4-1 → R4-2 → R4-7 → R6-6 → R4-5 | `access/views/` (roles, invite, requests, audit), `access/urls.py`, `access/templates/access/`, `access/service/requests.py`, `access/migrations/` from now on | R3-2, R3-3 merged; R6-6 after R6-1 |
| **L13** league settings and admin gate | R4-3 → R4-6 | `access/league_admin.py`, `league_manager/admin.py`, `league_table/admin.py`, `passcheck/admin.py`, `passcheck/forms.py` | R3-5, R3-6, R3-7 merged |
| **L14** isolation | R5-4 → R5-5 | `access/tests/isolation/`, the index migrations | R5-1, R5-2, R5-3 merged |
| **L15** export | R7-3 | `access/management/commands/export_league.py` | any time after R1-2; fills a free slot |
| **L16** contract | R7-1 → R7-2 → R7-4 → R7-5 | everything the old permission code touches | after the go-live (plan §2.1 step 3) |

That is **52 PRs**: 1 + 1 + 4 + 7 + 3 + 2 + 3 + 2 + 4 + 2 + 3 + 3 + 3 + 5 + 2 + 2 + 1 + 4.

### 2.1 Waves

```text
Wave 0   C: R0-1        L0: R0-6 (merges first, on the pre-R0 commit)
Wave 1   L1: R0-2 R0-3 R0-5 R0-4          L2: R1-1 → R1-2 → R1-4 → R1-3 → R1-8
Wave 2   L3: R1-7 → R1-5 → R1-6           L4: R2-1 → R2-2      L5: R2-3 → R2-6 → R2-4
         L2: R2-5 (after L1) → R3-1       L6: R6-1 → R6-2      L15: R7-3 (filler)
Wave 3   L8: R3-4 first, then L7, L9, L10, L11 as slots free
Wave 4   L12 (after R3-2, R3-3)  L13 (after R3-5..R3-7)  then L7's R5-1/R6-3, L9's R5-3,
         L10's R5-2, L14
Gate     all of R0–R6 merged → pre-checks B/C → silent test weekend → go-live (plan §2.1)
Wave 5   L10's R4-4 per league between seasons;  L16 after the go-live
```

The critical path is plan §7's: L2 → L3 → R2-4/R2-5 → L7's R3-2 → L12 → R5/R6 complete → test
weekend → go-live. The coordinator fills free slots by that order: a lane on the critical path
always gets the next free slot.

### 2.2 Concurrency

- **At most five workers at once** (§8, decision X1). The limits are the single equivalence stage,
  CI capacity and how fast Chris can review; more workers make the merge queue longer, not the
  plan shorter.
- A worker whose next PR waits for a merge stays open and idle (it costs nothing idle); it does not
  start another lane's work.
- A worker session closes when its lane's last PR is merged (the usual close-request to the hub).

## 3. Files several lanes touch

The lane table hands most files to one lane at a time. These are touched by more than one lane
over the plan's life; the rule says who goes first.

| File | Lanes, in order | Rule |
|---|---|---|
| `gamedays/api/gameday_views.py`, `gamedays/views.py` | L1 (R0-3) → L2 (R2-5) → L7 (R3-2, R5-1, R6-3) | Each lane starts only after the previous one's PR on this file is **merged**, not just open |
| `passcheck/api/views.py` | L1 (R0-5) → L2 (R2-5) → L10 (R3-5, R5-2, R4-4) | Same |
| `league_manager/chat_agent/data_access.py`, `home/service/home_service.py`, `gamedays/service/team_permission.py` | L2 (R1-8, R2-5) → L11 (R3-9) → L7 (R5-1) → L10 (R4-4) | Same |
| `officials/views.py` | L9 (R3-6, R3-7) → L13 (R4-3) | L13 starts after L9's R3-7 is merged |
| `core/authz/drf.py` | L3 (R1-5, R1-7) → L12 (R4-7) | Same |
| `league_manager/settings/base.py` | L2 (R1-2: `INSTALLED_APPS`) → L3 (R1-7: middleware) | One line each; the second rebases |
| `access/migrations/` | L2 → L12 → L14 | **One lane at a time owns the next migration number.** A worker renumbers its migration after every rebase; CI's `check_migrations` catches a clash |
| `gamedays/models.py` | L4 (R2-1, R2-2) → L8 (R3-4: `TeamLog`) → L16 (R7-1) | Same as the first row |
| `scripts/tenancy_matrix.txt`, `.circleci/scope-mapping.txt` | any lane that adds a model or a top-level path | Append-only in its block; on a conflict keep both lines |
| `packages/ls-client/src/permissions.ts` | L6 (R6-1) → L12 (R6-6) | Same as the first row |
| `AGENTS.md`, module `AGENTS.md`, `docs/topics/guides/` | the coordinator | Workers list doc changes in the PR body; the coordinator folds them in |

A worker that needs a file outside its lane **stops and asks the coordinator**. The coordinator
either moves the file into the lane (and tells the lane that owned it) or splits the change into a
PR of the owning lane. It never lets two open PRs edit the same file.

## 4. Branches, PRs and merging

- **Branch** from `origin/master` as `rbac/<pr id>-<slug>`, e.g. `rbac/r3-4-game-score`. Stacked
  PRs inside a lane use `gh stack`.
- **One PR per plan row.** Title = the row's title (conventional commit). The body links the row
  and copies its R-ids, its tests, its declared diffs (R0 only) and its rollback; it has the
  verification checklist (§6) and an **Equivalence: PENDING** section naming the probes and
  journeys that witness the change.
- **Ready for review, never draft**; signed commits (`git commit -s`).
- **Register every PR with the hub** right after opening it, so a review, a CI result or a merge
  wakes the worker.
- **Chris merges, bottom-up.** After every merge the coordinator tells the lanes whose open PRs sit
  on the same files to rebase onto `origin/master` (`git config rerere.enabled true`).
- **After a release** on master, `check_version_sequence` fails on every open branch cut before it.
  The fix is a rebase onto `origin/master`, never a merge of master into the branch. The
  coordinator announces it to all lanes after each release.

## 5. The coordinator's loop

The coordinator runs this whenever a session message, a hub wake-up or Chris arrives:

1. **Read the event.** A worker reports *opened* / *blocked* / *review fixed* / *done*; the hub
   reports a review, a CI result or a merge.
2. **Review.** For a newly opened or updated PR: spawn a fresh review agent with the plan row and
   the diff only (not the worker's reasoning). Findings go to the worker as one message. A PR is
   *ready for Chris* when CI is green, the review agent has nothing blocking and equivalence is
   clean.
3. **Stage queue.** One PR head at a time (FIFO, critical path first): ask Chris's laptop agent to
   deploy the head as `agent-candidate` on the agent stage and run the backend and frontend
   harness against `agent-ref`; post the redacted report on the PR. Every PR after R0 must show
   **zero diffs** (all areas *off*); R0 PRs show exactly their declared diffs. A report more than
   one rebase old is re-run. When a runtime merge lands, `agent-ref` is rebuilt first.
4. **Merge order.** Tell Chris which PRs are ready, bottom-up and critical path first, in one
   message.
5. **Unblock.** On a merge: tell the lanes that rebase (§3), mark the PR done in the ledger, and
   start any lane whose *Starts when* is now met, if a slot is free (§2.2).
6. **Decide or escalate.** A question the plan answers: answer it. A question that changes user
   behaviour or the plan's scope: ask Chris, then log the answer as a new decision (D43 onwards)
   in the requirements' decision log and tell the lane.
7. **Pre-checks.** Before each rollout step, prepare the plan §2.2 table for Chris (queries and
   expected results) and record his results, counts only, in the review's go-live log.

## 6. Verification per PR (worker)

The worker runs, before asking for review:

- `pytest` on the affected shards with the row's tests, including the kernel matrix for new actions;
  `black --check .`;
- `npm run verify` in every app touched;
- `python3 scripts/check_scope_coverage.py`, `check_app_boundaries.py --root .`, `lint-imports`;
- `check_branch_coverage.py` / `check_frontend_branch_coverage.py` on the shard;
- `check_query_assertions.py --base origin/master` (the plan's budget: ≤ 1 authorization query per
  request), `check_source_size_budget.py --base origin/master`;
- from R0-4 on: `check_tenancy_coverage.py`; from R3-1 on: `check_view_actions.py`;
- `check_version_sequence.py` (rebase if it fails).

Equivalence is run by the coordinator (§5.3): workers cannot reach the stage.

## 7. Ledger

The coordinator keeps one ledger: the tracking issue (§9), one checkbox per PR grouped by lane,
each with its PR link and state (*open*, *reviewed*, *equivalence clean*, *merged*). It is the only
place where status is written; workers report to the coordinator, who updates it. Decisions go to
the requirements' decision log, pre-check results to the review's go-live log.

## 8. Decisions for Chris (proposed defaults)

| # | Question | Default |
|---|---|---|
| X1 | How many workers at once? | **5.** Lower if CI or review queues grow beyond a day |
| X2 | Which permission mode for workers? | **Edits accepted automatically, commands as configured**; pushes and PRs allowed on `rbac/*` branches, never to `master` |
| X3 | Which model for workers and review agents? | **The coordinator's model**; review agents fresh per PR |
| X4 | Where is the ledger? | **A new tracking issue** (§9), linked from #2594. The coordinator does not comment on #2594, #2601 or #2641 |
| X5 | Who runs the production pre-checks and the stage? | **Chris** (or his laptop agent on request); workers and the coordinator have no production access |
| X6 | Does a lane's worker stay open while its PRs wait for review? | **Yes**, idle, so review comments reach the session that knows the code |

## 9. Tracking issue (draft, filed after approval)

**Title:** RBAC implementation: 52 PRs in parallel lanes (#2594)

**Body:** Executes the implementation plan v2 with the lanes of the agent execution plan. One
checkbox per PR, grouped by lane (L0–L16 and C), each linked to its PR once open. The coordinator
updates it; Chris merges. Exit: every box ticked, the go-live log complete, R7-5 merged.

## 10. Worker brief (one per lane)

The coordinator passes this as the task file when it spins up the lane's session (repo
`leaguesphere`, branch `rbac/<first pr id>-<slug>` from `origin/master`):

```text
You are worker <LANE> for the multi-tenant RBAC implementation.
Plan: docs/topics/planning/current/2026-12-01-multi-tenant-rbac-implementation-plan.md (your PR
rows in §3; decisions in the requirements' decision log).
Rules: docs/topics/planning/current/2026-12-08-multi-tenant-rbac-agent-execution-plan.md §2–§6.
Your coordinator is the session "<coordinator name>": report to it, ask it, never ask Chris.

Your PRs, in order: <ids>. Start with <first id>; start each next one only when the coordinator
says its dependencies are merged.
You may edit only: <owned paths> (plus new files under them and their tests). Anything else:
stop and ask the coordinator.

For each PR:
- branch rbac/<id>-<slug> from origin/master (gh stack when it builds on your previous PR);
- implement exactly the plan row: its files, its tests, its migration and rollback; every new
  check goes through decide() and is *off* by default, so behaviour does not change (R0 rows:
  only their declared diffs);
- run the §6 checklist; open the PR ready for review with the §4 body, signed commits;
- register it with the hub; message the coordinator "opened <id> <url>";
- work the review agent's and Chris's comments; rebase when the coordinator says so.
Never merge, never push to master, never touch production.
Done = all your PRs merged; then send the close-request to the hub and tell the coordinator.
```

## 11. Risks

| Risk | Answer |
|---|---|
| Merge queue grows faster than Chris reviews | X1 caps workers; the coordinator sends one ready-list per day, critical path first; independent review agents catch the routine findings before Chris looks |
| Rebase churn on the hot files (§3) | Lanes start only after the previous lane's PR on a hot file is merged; `rerere` on; PRs stay S/M as in the plan |
| A worker drifts from its row (extra scope, behaviour change) | The review agent checks the diff against the row; equivalence must be zero diffs after R0; scope changes go through the coordinator as decisions |
| Two lanes need the same new file (e.g. `access/urls.py`) | The lane table names the first owner; a later lane asks the coordinator, who hands the file over after the owner's PR merges |
| The stage is the bottleneck | One run per PR head, FIFO, critical path first; runs batched by Chris's laptop agent; a stale report is re-run only when it is more than one rebase old |
| A release turns every open branch red (`check_version_sequence`) | Expected; the coordinator announces the rebase after each release (§4) |
| Token cost of five sessions | Idle workers cost nothing; the review agent is the main extra cost, one per PR revision |
| The coordinator's own context fills | The ledger (§7) and the decision log hold all state, so a fresh coordinator session resumes from them |
