# ls_agent_stage — ref/cand stage for agent experiments

Two app containers sharing one stage database behind a basic-auth proxy: `ref`
(the baseline image) and `cand` (a candidate image that `watchtower-dev` can
swap), plus the harness users and a self-update timer.

## When it runs

`--tags ls.agent.stage`, and only where `services_enabled.agent_stage` is true
**and** `is_test_host`. The role itself refuses to run outside a test host, so a
mistaken `--limit` cannot deploy it to production.

Two shapes:

- **shared stage** (servyy-test): ref/cand sit on top of that host's stage stack
  and its `db-nonprod` database.
- **standalone** (`ls_agent_stage_standalone: true`, alphavps): the role brings its
  own MariaDB because the host has no stage stack.

## What it changes

- Agent-stage compose file, stage env file, nginx basic-auth config and user file.
- Harness users created from `create_harness_users.py.j2` — reads
  `agent_stage.{official,staff,team_manager,team_member}` from the secret cache.
- `cand-update` service + timer (pulls the candidate image on an interval).
- An `opentunnel`-published pair of loopback ports for the equivalence harness.

## Verify

```bash
ssh <host> 'docker ps --format "{{.Names}}\t{{.Status}}" | grep ls_agent_stage'
ssh <host> 'systemctl --user list-timers --all | grep cand-update'
curl -s -o /dev/null -w '%{http_code}\n' -u <basic-auth> https://<ref|cand>-<host>/
```

## Pitfalls

- `agent_stage.team_member.*` exists in the cache but is not in the fate ledger's
  own list; it was added to Vaultwarden on 2026-12-10 precisely so a refresh cannot
  drop it. The template reads it through `default({})` and silently skips the user
  when absent.
- The equivalence harness must run on the stage host, not inside the app container
  (512 MB limit), and only one run at a time.
