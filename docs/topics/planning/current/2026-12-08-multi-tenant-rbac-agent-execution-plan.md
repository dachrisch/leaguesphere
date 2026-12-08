# Multi-tenant RBAC: running the 52 PRs with parallel agents

| | |
|---|---|
| **Status** | Approved setup (Chris, 2026-12-08: decisions X1–X6 in §8). The #2594 checklist (§9) is added when the build starts |
| **Date** | 2026-12-08 |
| **Executes** | [Implementation plan v2](./2026-12-01-multi-tenant-rbac-implementation-plan.md) (52 PRs, R0–R7). This doc adds **no** scope: it says who builds which PR, in which order, and how the pieces meet. If the two disagree, the implementation plan wins |
| **Builds on** | The parallel-work rules of the [Phase 3b/8 plan](./2026-12-03-phase3b-phase8-parallel-plan.md) §2 (file ownership, shared-file protocol, stage queue), which worked for 16 streams |
| **Summary** | [The plan on one page](./2026-12-08-multi-tenant-rbac-overview.md) |

**In one paragraph.** One **coordinator** session (this RBAC session) owns the order of the PRs
and never writes product code. It spins up a **worker** session per **lane**: a chain of plan PRs
that touch the same files, so no two workers edit the same file at the same time. At most **three**
workers run at once. **Each worker owns its PRs end to end**: it builds them, has them reviewed by
an independent agent, gets them through CI and equivalence, works Chris's comments and keeps them
rebased. The coordinator only **stacks** them: it decides which PR builds on which, which lane
starts next, when lanes rebase and in which order Chris merges, and it holds the single stage slot.
Chris decides, merges and runs what needs production data. Nobody but Chris merges.

---

## 1. Roles

| Who | Does | Never |
|---|---|---|
| **Chris** | Merges PRs bottom-up; answers decisions; runs the production pre-checks (plan §2.2) and the equivalence stage on request; sets rollout modes at the test weekend and the go-live | — |
| **Coordinator** (this session, coordinator's model) | Stacks the PRs: spins up and briefs workers, says which PR builds on which, starts a lane when its dependencies are merged and a slot is free, tells lanes when to rebase, hands out the stage slot, sends Chris the merge order; keeps the #2594 checklist; logs new decisions | Writes product code; reviews or fixes a worker's PR; merges; touches production; decides a question that changes user behaviour |
| **Worker** (one per lane, smaller model, auto permission mode) | Owns its PRs end to end: builds them in order on its own branches, editing only the files it owns; runs the checklist (§6); has each PR reviewed by an independent review agent and fixes the findings; requests its equivalence run when the coordinator gives it the stage slot; registers each PR with the hub; works Chris's comments and CI; rebases when told | Edits a file it does not own; merges; changes behaviour beyond the PR row's declared diffs; starts the next PR before the coordinator says its dependencies are merged |
| **Review agent** (spawned by the worker per PR revision, coordinator's model) | Reads the PR diff against its plan row cold: correctness, the row's tests, declared diffs, file ownership | Edits the branch |
| **Hub** | Starts and closes sessions; wakes a worker when its PR gets a review, a CI result or a merge | — |

A worker that needs a decision asks the coordinator, never Chris directly, so that every decision
is logged in one place.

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

- **At most three workers at once** (X1). The limits are the single equivalence stage, CI capacity
  and how fast Chris can review; more workers make the merge queue longer, not the plan shorter.
  In wave 3 the coordinator starts L8 (scoring) first, then L7 (gamedays, critical path), then
  whichever of L9–L11 unblocks the most.
- A worker whose next PR waits for a merge stays open and idle, so that review comments reach the
  session that knows the code (X6). An idle worker still holds its slot; it does not start another
  lane's work.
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
- **Chris merges, bottom-up**, in the order the coordinator sends him. After every merge the
  coordinator tells the lanes whose open PRs sit on the same files, or on the merged PR, to rebase
  onto `origin/master` (`git config rerere.enabled true`); each worker rebases its own PRs.
- **After a release** on master, `check_version_sequence` fails on every open branch cut before it.
  The fix is a rebase onto `origin/master`, never a merge of master into the branch. The
  coordinator announces it to all lanes after each release.

### 4.1 Merge points

Every merge belongs to one of two kinds. Nothing merges outside this list.

**Kind S — safe merges: merge one by one as soon as ready, no behaviour change.** A PR of this kind
is merged on its own, whenever it is ready and its dependencies are merged. Ready means CI green,
the review agent has nothing blocking, and equivalence shows **zero diffs** against `agent-ref`
with every area *off*. That zero-diff run is the proof that nothing changed; a PR that shows a
diff is not kind S and does not merge. A UI PR keeps today's screens while its area is *off*: the
permission data comes through `decide()`, which returns the old rule's answer, and the league
switcher stays hidden until a league is *on*.

| Set | PRs | Extra condition before merging |
|---|---|---|
| S0 baseline | R0-6 | **First merge of all**, on the pre-R0 commit; its hash is recorded (R7-4 compares against it) |
| S1 docs and CI | R0-1, R0-4, R3-1 | none |
| S2 foundation | R1-1 … R1-8 | none (new tables and endpoints only; `/api/me/*` is new, nothing existing changes) |
| S3 data and tools | R2-2, R2-3, R2-4, R2-5, R2-6 | none on merge. Running `seed_roles` or applying links writes rows that stay without effect while every area is *off* |
| S3* data with a pre-check | R2-1 | Pre-check **B1** done (duplicates reported and merged on a prod clone); deploy outside gameday hours |
| S4 route writes | R3-2, R3-3, R3-5 … R3-9 | none |
| S4* route writes with a pre-check | R3-4 | Pre-check **B5** snapshot stored (R3-4 makes `TeamLog.author` `SET_NULL`) |
| S5 self-administration | R4-1, R4-2, R4-3, R4-5, R4-6, R4-7, and R4-4's code | none (`people`, `admin` and `team-accounts` are *off*; R4-4's command refuses while its areas are *off*) |
| S6 visibility | R5-1 … R5-4 | none |
| S6* indexes | R5-5 | Deploy outside gameday hours (index builds on the big tables) |
| S7 frontend | R6-1 … R6-6 | none |
| S8 export | R7-3 | none; any time after R1-2 |
| S9 audit and load test | R7-4 | After M3; test code and reports only. It must be merged before M5 |

**Kind M — behaviour-change points: a fixed set that must be ready together, merged or switched
together, and announced.** Each point has a fixed list of PRs or switches. The coordinator does not
send the set to Chris until every member is ready. Chris merges or switches them on the same day,
in one release, after the notice.

| Point | Members | Behaviour that changes | Preconditions | Undo |
|---|---|---|---|---|
| **M1 · live fixes** | R0-2, R0-3, R0-5 (merged together) | Drafts hidden on every gameday read route and the snapshot; gameday creation only for staff and existing authors; the roster PUT gated; the team-manager button fixed (R0-2) | S0 merged and deployed; pre-checks A1, A2; one intended-diff file for the three, checked on the stage; a short note to the league admins | Revert the PR that misbehaves. After M1, `agent-ref` is rebuilt once, and from then on every PR must show zero diffs |
| **M2 · build complete → test weekend** | Every PR of S0–S7 and M1 merged (all of R0–R6, 47 PRs) | None for users: every league and area goes to *shadow*, the old rules still decide | Pre-checks B1–B8 and C1–C4 (plan §2.2); seed loaded per league | Areas back to *off* |
| **M3 · go-live** | A switch, no merge: every league, areas 1–7 and the platform areas to *on* together | Everything in the [overview](./2026-12-08-multi-tenant-rbac-overview.md)'s "who can do what" | M2's weekend clean (pre-check D1); D2–D4; a notice to every league admin a week ahead; a weekday without gamedays | `set_rollout` per league and area back to *shadow* |
| **M4 · team accounts, per league** | A command, no merge: `retire_team_accounts --league <slug>` (R4-4) | That league's shared team accounts stop working | Pre-checks E1–E3; between seasons | `--reactivate`, also per team |
| **M5 · point of no return** | R7-1 and R7-2 (merged together), with the removal of the `AUTHZ_CONTEXT` flag | The old rules are deleted and `is_staff` only opens the Django admin. *Off* no longer means "today's behaviour", so a league can no longer be switched back | Every league *on* through at least two gameday weekends with no rollback; R7-4's audit and load test done; Chris's explicit go | Revert both PRs together (the tables still exist) |
| **M6 · drop the old tables** | R7-5 (alone), one release after M5 | None visible; the legacy permission tables are gone | M5 deployed for one release; a backup taken | Restore from that backup |

**Merge freeze.** From the start of M2's test weekend until one gameday weekend after M3, only fixes
for problems the weekend or the go-live found are merged. Each fix is kind S (zero diffs with the
affected area *off*) or becomes part of the open point.

## 5. The coordinator's loop

The coordinator only stacks; everything inside a PR is the worker's. It runs this whenever a
session message, a hub wake-up or Chris arrives:

1. **Read the event.** A worker reports *opened* / *blocked* / *ready* / *done*; the hub reports a
   merge or a release.
2. **Stage slot.** One PR head on the agent stage at a time (FIFO, critical path first). The
   coordinator gives the slot to the next worker in line; the worker asks Chris's laptop agent to
   deploy its head as `agent-candidate`, run the backend and frontend harness against `agent-ref`
   and posts the redacted report on its PR, then hands the slot back. Every PR after R0 must show
   **zero diffs** (all areas *off*); R0 PRs show exactly their declared diffs. When a runtime merge
   lands, the coordinator has `agent-ref` rebuilt before the next slot.
3. **Merge order.** A PR is *ready* when its worker reports CI green, its review agent has nothing
   blocking and its equivalence report is clean. The coordinator sends Chris the ready **kind S**
   PRs once a day, bottom-up and critical path first. A **kind M** point (§4.1) goes to Chris only
   as a whole, when every member is ready and its preconditions are met.
4. **Unblock.** On a merge: tell the lanes that must rebase (§3), tick the PR on #2594, tell a
   lane when its next PR's dependencies are merged, and start a new lane when one closes and its
   *Starts when* is met (§2.2). After a release on master, tell every open lane to rebase (§4).
5. **Decide or escalate.** A question the plan answers: answer it. A question that changes user
   behaviour or the plan's scope: ask Chris, then log the answer as a new decision (D43 onwards)
   in the requirements' decision log and tell the lane.
6. **Pre-checks.** Before each rollout step, prepare the plan §2.2 table for Chris (queries and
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
- `check_version_sequence.py` (rebase if it fails);
- an **independent review agent** on the coordinator's model, given only the plan row and the diff
  (not the worker's reasoning); the worker fixes every blocking finding and lists the rest in the
  PR body.

Then, when the coordinator gives it the stage slot, the equivalence run (§5.2).

## 7. Ledger

The ledger is a **checklist on #2594** (X4): one checkbox per PR, grouped by lane, each with its PR
link. Only the coordinator edits it, and only that checklist block; it does not comment on #2594,
#2601 or #2641 otherwise. Workers report to the coordinator, who ticks a box when Chris merges.
Decisions go to the requirements' decision log, pre-check results to the review's go-live log.

## 8. Decisions (Chris, 2026-12-08)

| # | Question | Decided |
|---|---|---|
| X1 | How many workers at once? | **3** |
| X2 | Permission mode and responsibility | **Auto permission mode.** Each worker is responsible for its own PRs end to end; the coordinator only stacks them (order, dependencies, rebases, stage slot, merge order). Pushes and PRs on `rbac/*` branches only, never to `master` |
| X3 | Models | **A cheaper model for workers** (Sonnet); review agents and the coordinator on the coordinator's model |
| X4 | Where is the ledger? | **A checklist on #2594**, edited only by the coordinator |
| X5 | Who runs the production pre-checks and the stage? | **Chris** (or his laptop agent on request); workers and the coordinator have no production access |
| X6 | Does a worker stay open while its PRs wait for review? | **Yes**, idle, holding its slot |

## 9. Checklist for #2594 (added when the build starts)

A block appended to #2594's description, between `<!-- rbac-ledger -->` markers so that the
coordinator only ever rewrites that block:

```text
### RBAC implementation ledger (plan v2, lanes of the agent execution plan)
- [ ] C   R0-1
- [ ] L0  R0-6
- [ ] L1  R0-2 · R0-3 · R0-5 · R0-4
- [ ] L2  R1-1 · R1-2 · R1-4 · R1-3 · R1-8 · R2-5 · R3-1
- … one line per lane, one box per PR, each id linked to its PR once open
```

Exit: every box ticked, the go-live log complete, R7-5 merged.

## 10. Worker brief (one per lane)

The coordinator spins up the lane's session with the session tool (repo `leaguesphere`, branch
`rbac/<first pr id>-<slug>` from `origin/master`, auto permission mode, Sonnet) and passes this as
the task file:

```text
You are worker <LANE> for the multi-tenant RBAC implementation. You own your PRs end to end.
Plan: docs/topics/planning/current/2026-12-01-multi-tenant-rbac-implementation-plan.md (your PR
rows in §3; decisions in the requirements' decision log).
Rules: docs/topics/planning/current/2026-12-08-multi-tenant-rbac-agent-execution-plan.md §2–§6.
Your coordinator is the session "<coordinator name>". It only stacks: it tells you when a PR's
dependencies are merged, when to rebase and when you have the stage slot. Ask it, never Chris.

Your PRs, in order: <ids>. Start with <first id>; start each next one only when the coordinator
says its dependencies are merged.
You may edit only: <owned paths> (plus new files under them and their tests). Anything else:
stop and ask the coordinator.

For each PR:
- branch rbac/<id>-<slug> from origin/master (gh stack when it builds on your previous PR);
- implement exactly the plan row: its files, its tests, its migration and rollback; every new
  check goes through decide() and is *off* by default, so behaviour does not change (R0 rows:
  only their declared diffs);
- run the §6 checklist, including an independent review agent on the coordinator's model given
  only the plan row and your diff; fix what it finds;
- open the PR ready for review with the §4 body, signed commits; register it with the hub;
- message the coordinator "opened <id> <url>", then ask it for the stage slot; run the
  equivalence check through Chris's laptop agent and post the report; hand the slot back;
- when CI, review and equivalence are clean, message the coordinator "ready <id>";
- work Chris's comments and CI failures yourself; rebase when the coordinator says so.
Never merge, never push to master, never touch production.
Done = all your PRs merged; then send the close-request to the hub and tell the coordinator.
```

## 11. Risks

| Risk | Answer |
|---|---|
| Merge queue grows faster than Chris reviews | X1 caps workers at three; the coordinator sends one ready-list per day, critical path first; each worker's independent review agent catches the routine findings before Chris looks |
| Rebase churn on the hot files (§3) | Lanes start only after the previous lane's PR on a hot file is merged; `rerere` on; PRs stay S/M as in the plan |
| A worker drifts from its row (extra scope, behaviour change) | The review agent, on the stronger model, checks the diff against the row; equivalence must be zero diffs after R0; scope changes go through the coordinator as decisions |
| The smaller worker model misses something | The review agent runs on the coordinator's model; the kernel matrix tests and zero-diff equivalence are hard gates the model cannot talk its way past |
| Two lanes need the same new file (e.g. `access/urls.py`) | The lane table names the first owner; a later lane asks the coordinator, who hands the file over after the owner's PR merges |
| The stage is the bottleneck | One run per PR head, FIFO, critical path first; runs batched by Chris's laptop agent; a stale report is re-run only when it is more than one rebase old |
| A release turns every open branch red (`check_version_sequence`) | Expected; the coordinator announces the rebase after each release (§4) |
| Token cost | Three workers on the smaller model; idle workers cost nothing; the review agent is the main extra cost, one per PR revision |
| The coordinator's own context fills | The #2594 checklist (§7) and the decision log hold all state, so a fresh coordinator session resumes from them |
