# Public-surface golden bodies (RBAC R0-6)

Recorded, normalised bodies of the anonymous public surface, recorded on the
**pre-R0 commit**, and a golden test that replays them. Reuses the harness
(`probes.py`, `normalise.py`, `diff.py`, `transport.py`); `surface.json` only
names which manifest probes belong to the surface:

gameday list page and API (`/gamedays/`, `/api/gamedays/`, `/api/gameday/list/`),
gameday detail page/API, games (`/api/gamedays/<id>/games/`), league table
page and standings, liveticker page/API/feed, snapshot (all `include` forms),
scorecard config.

The four snapshot probes (`snapshot-api`, `snapshot-standings`,
`snapshot-live`, `gameday-standings-api`) are `extra_probes` pinned to **one
small league+season** (`league=26&season=5`) instead of the whole database:
unscoped, the same four bodies were ~14 MB, dominated by a 8.9 MB
`?include=live` payload over 2 407 gamedays. That pair is the smallest one that
still carries real games, results and a standings row, so the same endpoints
and response shapes are exercised while the committed bodies stay reviewable
(~25 KB for all four). The ids are stage-specific on purpose: the bodies are
recorded from that stage and only replay there.

The pre-R0 stage clone holds only `DRAFT` and `PUBLISHED` gamedays (no
`COMPLETED` one), so no probe can be sampled from the manifest's `completed`
category; the per-gameday probes come from the designer/canvas categories.

`/leaguetable/` has no index page (404 on prod, stage and the agent stage), so
the shared manifest points the league-table probe at the concrete
`/leaguetable/dffl/` page the load test uses.

## Record (once, on the pre-R0 stage; run by Chris's laptop agent)

```bash
python3 scripts/equivalence/public_golden/golden.py record \
  --url "$STAGE_URL" --username "$LS_AGENT_BASIC_USER" --password "$LS_AGENT_BASIC_PASSWORD"
git add scripts/equivalence/public_golden/bodies   # commit; index.json holds the baked sha
```

Refuses to record any non-200 answer. The index stores paths and hashes, never the host.

## Replay / golden test

```bash
python3 scripts/equivalence/public_golden/golden.py replay --url "$STAGE_URL" ...
LS_GOLDEN_URL="$STAGE_URL" python3 -m pytest scripts/equivalence/tests/test_public_golden.py
```

Diffs name paths and kinds only (no values). The live test is skipped while
`bodies/index.json` is absent or `LS_GOLDEN_URL` is unset; the offline tests
(record, replay, drift, status change, error refusal) always run.

## Re-record after R0

Once R0's last PR lands: replay, review the delta against R0-3's declared
diffs, accept them, re-record and commit. R1–R6 then diff against that.
