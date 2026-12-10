---
name: agent-stage-progress
description: Use after every turn of agent-stage equivalence work (a W1/W2/W3 run wave from a #2868/#2914-style issue, or any ref-vs-cand run batch) to render progress with a clear progress bar. Triggers on "where are we with the runs", "progress", "status of the wave", or whenever you finish a step (ref rebuild, candidate build, pickup, run, cleanup) and report back. Not for general project status (use status-visual for that).
type: skill
---

# Agent-stage run progress

One compact block per turn, same shape every time, so a reader can compare two
turns at a glance. Facts come from the stage, never from memory: re-read the run
table in the issue, the report files on the stage host (`~/harness/*.md`), the
tunnels' `/health/version/`, and `gh run view` for image builds.

## Shape (in this order, nothing else)

1. **Goal, two lines.**
   `**Wave** - <the issue's one-line purpose, e.g. W3 runs: 4 lanes + a first shadow run, zero diffs expected>`
   `**Now** - <the single step this turn is about>`
2. **One progress bar for the whole wave**, then one bar per run in a table.
3. **Runs table** - one row per run: run id from the issue, candidate head,
   setting, status mark, diffs.
4. **Blocking / decisions** - only rows that gate the next step.
5. **Next 3 moves.**

## Progress bars

```
filled = round(10 * done / total); bar = "█" * filled + "░" * (10 - filled)
WAVE  ███████░░░  7/10   <short label of what the 7 are>
```

- A step counts as **done** only when its artifact exists: a report file with a
  diff count for a run, `/health/version/` = the built sha for a deploy, a merge
  commit for a merge.
- Count steps, not minutes: `ref rebuild · 4 runs (1, 3, 3b, 4, 2) · cleanup ·
  report · C-done` = 10 steps for a W3 wave.
- Always print `x of y` next to the bar. Never a bar without counts.

## Runs table

| Run | Cand | Setting | Status | Diffs |
|---|---|---|---|---|
| 1 · L5 | `a25dc0882` | default | ✅ | 0 |
| 3 · L2 top | `0da953550` | default | ✅ | 0 |
| 3b · shadow | `0da953550` | `AUTHZ_CONTEXT` on, areas shadow | ✅ | 0 (no widenings) |
| 4 · L6 top | `caf60dc1a` | `AUTHZ_CONTEXT` on | 🟡 running | ? |
| 2 · L4 top | `905066ada` | default + migration | ⬜ | ? |

Marks: `✅` finished and reported · `🟡` in flight · `⬜` not started ·
`❌` failed or blocked · `?` unknown. A run is `✅` only when its report exists
**and** has been posted to the PR; a green image build or a picked-up sha is
still `🟡`.

## Rules that keep it honest

- **Name the pending thing**: `🟡 waiting for image build` / `🟡 cand pickup` /
  `🟡 harness run` - not just "in progress".
- **A passing selftest is not a passing run**: the noise floor can pass while
  the full runner OOMs. Report both separately.
- **Environment problems are blocker rows, not run failures**: e.g. `cand OOM at
  350m cap → raised to 450m, run 3 re-run`, or `first 3b attempt died on
  RemoteDisconnected, retried`.
- **Never claim a sha you did not read**: print `/health/version/` values as
  returned, shortened to 9 chars.
- **One line per fact**; no prose between the sections. If a turn changed
  nothing, say `no change` in the Now line and keep the same bars.

## Worked example

**Wave** - W3 runs: four lanes plus a first shadow run, zero diffs expected.
**Now** - run 4 (L6 top) in flight; run 2 (migration) queued last.

```
WAVE  ██████░░░░  6/10   ref rebuilt · runs 1, 3, 3b, 4 · run 2 · cleanup · report · C-done
```

| Run | Cand | Setting | Status | Diffs |
|---|---|---|---|---|
| 1 · L5 | `a25dc0882` | default | ✅ | 0 |
| 3 · L2 top | `0da953550` | default | ✅ | 0 |
| 3b · shadow | `0da953550` | shadow | ✅ | 0 · 0 widenings |
| 4 · L6 top | `caf60dc1a` | `AUTHZ_CONTEXT` on | 🟡 harness run | ? |
| 2 · L4 top | `905066ada` | + migration | ⬜ | ? |

**Blocking**

| Item | Owner |
|---|---|
| run 2 must be last (its migration changes the DB for ref too) | me |
| caps raised 350m→450m after an OOM on the snapshot probe | me |

**Next 3 moves**
1. Read run 4's report, post it on #2896.
2. Move cand to `905066ada`, apply the migration, capture its output, run 2.
3. Reset areas to off, `AUTHZ_CONTEXT` off, cand to master; post `C-33 done`.
