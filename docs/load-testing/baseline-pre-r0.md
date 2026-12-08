# k6 baseline on the pre-R0 commit (RBAC R0-6)

Status: **PENDING** (needs the stage slot; run by Chris's laptop agent). No
numbers below are measured yet; R7-4 compares its 3-league run against them.

Script: `load-test-k6.js` (unchanged; 10 stages 1→10 VUs, 1 min each, random
GET over `/gamedays/`, `/leaguetable/dffl/`, `/officials/team/all/list/`,
`/gamedays/gameday/718/`; thresholds p95<2000 ms, p99<3000 ms).

## Command

```bash
k6 run -e TARGET_HOST="$STAGE_URL" --summary-export docs/load-testing/baseline-pre-r0.summary.json load-test-k6.js
```

The script defaults to production: `-e TARGET_HOST` is mandatory. Basic-auth in front of the stage: use `https://user:pass@host` in `TARGET_HOST`
(not committed) or run from the tunnel. Record the commit:

| field | value |
|---|---|
| pre-R0 commit (`/health/version/` sha) | PENDING |
| date / stage | PENDING |
| http_req_duration p50 / p95 / p99 | PENDING |
| error rate | PENDING |
| requests/s | PENDING |

Check that `/gamedays/gameday/718/` exists on the stage clone before the run.
