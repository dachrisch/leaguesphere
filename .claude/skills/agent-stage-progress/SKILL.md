---
name: agent-stage-progress
description: Use after every turn of agent-stage equivalence work (a W1/W2/W3 run wave from a #2868/#2914-style issue, or any ref-vs-cand run batch) to render progress as a timeline with a progress bar and each run's result. Triggers on "where are we with the runs", "progress", "status of the wave", or whenever you finish a step (ref rebuild, candidate build, pickup, run, cleanup) and report back. Not for general project status (use status-visual for that).
type: skill
---

# Agent-stage run progress

One compact block per turn, same shape every time, so two turns can be compared
at a glance. Facts come from the stage, never from memory: re-read the run table
in the issue, the report files on the stage host (`~/harness/*.md`), the
tunnels' `/health/version/`, and `gh run view` for image builds.

## Shape (in this order, nothing else)

1. **Goal, two lines.**
   `**Wave** - <the issue's one-line purpose>`
   `**Now** - <the single step this turn is about>`
2. **One counted progress bar** for the whole wave.
3. **The timeline** - one line per step, in plan order, result inline.
4. **Next 3 moves** (only when the wave is not finished).

No tables anywhere.

## Progress bar

```
filled = round(10 * done / total); bar = "█" * filled + "░" * (10 - filled)
WAVE  █████░░░░░  5/10   ref · runs 1, 3, 3b, 4 · run 2 · cleanup · reports · done
```

- A step counts as **done** only when its artifact exists: a report file with a
  diff count for a run, `/health/version/` equal to the built sha for a deploy,
  a merge commit for a merge.
- Always print `x of y`. Count steps, not minutes.

## Timeline

```
ref rebuild   ✅  agent-ref 9d9c9ff4c  digest sha256:b3b6d34d  healthy · proxy 200
run 1 · L5    ✅  a25dc0882  ref 9d9c9ff4c  69 probes  0 diffs  0 skipped  posted #2893
run 3 · L2    ✅  0da953550  69 probes  0 diffs  (caps 350m→450m: snapshot probe OOM-killed)  posted #2901
run 3b shadow ✅  0da953550  AUTHZ_CONTEXT=on · areas shadow · 69 probes  0 diffs
                  0 widenings, narrowings only (no grants seeded)  posted #2901
run 4 · L6    ✅  caf60dc1a  AUTHZ_CONTEXT=on  69 probes  0 diffs
run 2 · L4    🟡  905066ada  image build in progress
cleanup       ⬜  areas → off · AUTHZ_CONTEXT → off · cand → master
reports       ⬜  run 4 on #2896 · run 2 on #2898
C-33 done     ⬜  comment + tick on #2868, close #2914
```

Marks: `✅` finished and reported · `🟡` in flight · `⬜` not started ·
`❌` failed or blocked · `?` unknown.

- One line per step, aligned: step name, mark, then the facts.
- A run line carries: candidate head (9 chars), setting when not default, probe
  count, diff count, skipped count, and where the report was posted.
- An in-flight line says **what** it waits for: `image build`, `cand pickup`,
  `harness run`.
- Parentheses carry the environment story that matters (`OOM at 350m`,
  `retried after RemoteDisconnected`), so a later reader is not surprised.
- A run is `✅` only when its report exists **and** is posted; a green image
  build or a picked-up sha is still `🟡`.
- A passing noise floor is not a passing run: say both if both happened.
- Never print a sha you did not read; shorten to 9 characters.
- If a turn changed nothing, keep the same bar and write `no change` on the
  `Now` line.

## Next 3 moves

Numbered, dependency-ordered, each naming its issue or PR. Skip the section
entirely when the wave is done.

## Worked example

**Wave** - W3 runs: four lanes plus a first shadow run, zero diffs expected.
**Now** - run 4 (L6 top) in flight; run 2 (migration) queued last.

```
WAVE  ██████░░░░  6/10   ref · runs 1, 3, 3b, 4 · run 2 · cleanup · reports · done
```

```
ref rebuild   ✅  agent-ref 9d9c9ff4c  healthy · proxy 200
run 1 · L5    ✅  a25dc0882  69 probes  0 diffs  posted #2893
run 3 · L2    ✅  0da953550  69 probes  0 diffs  (after the cap fix)  posted #2901
run 3b shadow ✅  0da953550  shadow  0 diffs  no widenings  posted #2901
run 4 · L6    🟡  caf60dc1a  AUTHZ_CONTEXT=on  harness run in progress
run 2 · L4    ⬜  905066ada  default + migration (must stay last)
cleanup       ⬜
reports       ⬜
C-33 done     ⬜
```

**Next 3 moves**
1. Read run 4's report, post it on #2896.
2. Move cand to `905066ada`, apply the migration, capture its output, run 2, post on #2898.
3. Reset areas to off, `AUTHZ_CONTEXT` off, cand to master; `C-33 done` on #2868, close #2914.
