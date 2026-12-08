# Public-surface golden bodies (RBAC R0-6)

Recorded, normalised bodies of the anonymous public surface, recorded on the
**pre-R0 commit**, and a golden test that replays them. Reuses the harness
(`probes.py`, `normalise.py`, `diff.py`, `transport.py`); `surface.json` only
names which manifest probes belong to the surface:

gameday list page and API (`/gamedays/`, `/api/gamedays/`, `/api/gameday/list/`),
gameday detail page/API, games (`/api/gamedays/<id>/games/`), league table
page and standings, liveticker page/API/feed, snapshot (all `include` forms),
scorecard config.

The pre-R0 stage clone holds only `DRAFT` and `PUBLISHED` gamedays (no
`COMPLETED` one), so the per-gameday standings probe cannot expand from the
manifest's `completed` category there. It stays in the surface as an
`extra_probes` entry sampled from the `designer-template` category instead —
same `/api/snapshot/?league=…&season=…&include=games,standings` endpoint and
payload; the standings shape itself is additionally recorded by
`snapshot-standings`.

`/leaguetable/` has no index page (404 on prod, stage and the agent stage), so
the league-table probe is recorded against the concrete `/leaguetable/dffl/`
page the load test uses (an `extra_probes` entry, too).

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
