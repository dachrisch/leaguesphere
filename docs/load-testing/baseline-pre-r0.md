# k6 baseline on the pre-R0 commit (RBAC R0-6)

Status: **RECORDED** 2026-12-08 on the pre-R0 commit, on the agent stage's
pinned `ref` side through its basic-auth route. R7-4 compares its 3-league run
against these numbers.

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
| pre-R0 commit (`/health/version/` sha) | `1701d57c0c6dd4c7528bc864c3a01368258d7d32` |
| date / stage | 2026-12-08 / agent stage, pinned `ref` side (basic-auth route, from the operator laptop) |
| http_req_duration p50 / p95 / p99 | 0.79 s / 1.61 s / 1.99 s (both thresholds passed; avg 0.83 s, max 13.4 s) |
| error rate | 0.00 % (0 of 2 962 requests, 100 % of checks passed) |
| requests/s | 4.93 (2 962 requests in 10 min, 637 MB received) |

The full export is `baseline-pre-r0.summary.json`.

Check that `/gamedays/gameday/718/` exists on the stage clone before the run.
