---
name: agent-stage
description: Use whenever LeagueSphere work touches the agent stage or its equivalence baseline — re-applying the ls.agent.stage Ansible tag, moving the ref/cand images, reading /health/version/ from either side, the opentunnel routes, harness accounts/credentials, or asking another host to run the stage. Codey/opencode-server agents cannot reach the LXC stage; only the laptop can. Consult this before running or requesting ANY stage operation.
type: skill
---

# Agent stage

A prod-clone deployment used to prove, by diffing ref vs cand, that a Phase
refactor behaves exactly like the code it replaces. It is a **service**
(`services_enabled.agent_stage`) that can run on any test host:

| Host | State | Notes |
|---|---|---|
| **`alphavps`** (`2a01:8740:1:fa3::54ad`, 2 vCPU / 2 GB / 30 GB KVM) | **active since 2026-12-09** | standalone shape: owns its MariaDB, env file and volumes. The product is cancelled (~27 Dec), so treat it as temporary |
| `servyy-test.lxd` (LXC, 16 GB) | dormant | the long-lived fallback; `lxc start servyy-test` brings it back. Non-standalone shape: it borrows the stage stack's env file, `db_nonprod_backend` network and media volume |

Both are reachable by SSH from the **laptop only**. Agents running on the
opencode/codey server must request stage operations from a laptop agent.

## What is running where

| Service | Image | How it changes |
|---|---|---|
| `ls_agent_stage.ref` | `leaguesphere/backend:agent-ref` | Built from the phase **base commit**; moves only when the image is rebuilt and `ls.agent.stage` is re-applied |
| `ls_agent_stage.www-ref` | `leaguesphere/frontend:agent-ref` | Same base commit as ref, rebuilt with it |
| `ls_agent_stage.cand` | `leaguesphere/backend:agent-candidate` | `ls-agent-cand-update.timer` pulls a new image every ~5 min, health-gated |
| `ls_agent_stage.www-cand` | `leaguesphere/frontend:agent-candidate` | Same timer, one compose operation |
| `ls_agent_stage.proxy` | nginx basic auth | Loopback ports 18081 (ref) / 18082 (cand) |

Both backends read and write **the same database**. Basic auth user/password
and the harness role credentials live in the Vaultwarden cache
(`ansible/plays/vars/secrets.yml` → `agent_stage.*`); the standalone shape also
has a `db-nonprod.mariadb` service inside the project (container name equals
`ls_db_sync_target_container`). Public opentunnel routes (not secrets — they are
in CT logs; **they change when the stage moves**):

- alphavps: ref `https://5998a034d622e0a7.ytlqmvfpmm7f.opentunnel.xyz`,
  cand `https://df16254cc30d77f4.ytlqmvfpmm7f.opentunnel.xyz`
- servyy-test: ref `https://4c674588450f112f.tqmkqsd5pajm.opentunnel.xyz`,
  cand `https://12b40f208cf3024f.tqmkqsd5pajm.opentunnel.xyz`

Confirm the live routes with `opentunnel route list` on the stage host rather
than trusting remembered URLs.

## Host capability matrix

| Need | Laptop | codey / opencode server |
|---|---|---|
| SSH access to `alphavps` / `servyy-test.lxd` | YES | NO — do not attempt |
| Run `./servyy-test.sh --limit <host> --tags ls.agent.stage` | YES | NO — ask a laptop agent |
| Add/list opentunnel routes | YES | NO |
| Read harness credentials | Vaultwarden cache in the checkout (`secrets.yml`) | same cache |
| Build/push agent images | `gh workflow run` with repo scope | `gh workflow run` with repo scope |
| Run equivalence harness | on the stage host (`~/harness`) | on the stage host |

The `servyy-container` repo is on Forgejo (`git@ci.lehel.xyz:lehel/servyy-container.git`);
the GitHub copy is archived and read-only.

## Rules that prevent incidents

- Use **only** `--tags ls.agent.stage` (plus one `--tags ls.db.sync` when a
  fresh prod clone is wanted). Never run `ls.app.stage` on the stage host.
- `ls.db.sync` re-clones the stage DB and deletes the harness accounts; the
  role re-creates them on the next `ls.agent.stage` apply.
- Keep the stage until Phase 5. Do not tear it down between layers.
- Never bypass `secret_seed_guard.yml` with
  `-e secret_seed_guard_allow_generate=true`; regenerated seeds break running
  databases, restic repos and app credentials.
- Never put credential values in chat, PRs or messages. Read them from the
  secret file and use them in-process only.
- cand moves by timer after an image build — no second Ansible run for it.
- Test environment only. No prod/public-stage changes from this workflow.

## Re-apply ref on the laptop (exact procedure)

1. Use the canonical upstream `dachrisch/servyy-container`, not the personal
   fork at `~/dev/infrastructure/container` (that fork lacks the
   `ls_agent_stage` role). Clone into a scratch dir and unlock git-crypt with
   the key already present in the fork:
   `git-crypt unlock <fork>/.git/git-crypt/keys/default`.
2. In a fresh clone, copy the canonical machine-local seed files
   `ansible/plays/vars/.<name>` from the owning checkout into the clone's
   `ansible/plays/vars/`. The seed guard will tell you exactly which names are
   missing; do not generate replacements.
3. From the clone's `ansible/` directory:
   ```bash
   ./servyy-test.sh --limit servyy-test.lxd --tags ls.agent.stage
   ```
   Check the recap: `failed=0`, `unreachable=0`.
4. Verify the expected phase base SHA:
   ```bash
   python3 scripts/check_agent_stage.py \
     --secret <path>/secret_agent_stage.yaml --side ref \
     --expect-sha <phase-base-sha>
   ```
   The bundled script prints only HTTP status and `sha`, never credentials.
   Equivalent manual check: `GET /health/version/` on the ref route with basic
   auth from that secret file.
5. Report back the recap line, HTTP status, observed SHA and (if relevant) the
   `opentunnel route list` output.

## Requesting a stage operation from codey

Do not probe for LXD sockets, SSH to the stage, or guess credentials. Send a
directed message to a laptop agent (via `session_list` / `session_send`, or the
user if no peer is registered) containing:

- the goal and the exact phase base SHA expected on ref;
- the exact command to run, including `--limit servyy-test.lxd --tags ls.agent.stage`;
- the verification command/endpoint and expected SHA;
- constraints: no `ls.db.sync`, no `ls.app.stage`, no prod, no secret values in chat;
- what to report back (recap, HTTP status, observed SHA, route list if changed).

## Moving cand / building images

Build via the app repo's `.github/workflows/deploy.yaml` (inputs
`agent_tag` = `agent-candidate` / `agent-ref`, `agent_candidate_ref` = the ref
or stack-head SHA):

```bash
gh workflow run deploy.yaml -f agent_tag=agent-candidate -f agent_candidate_ref=<stack-head-sha>
```

cand updates itself via the timer. To move ref, build `agent-ref` from the phase
base commit first, then have the laptop re-apply `ls.agent.stage`.

## Equivalence runs (after the stage is at the right SHAs)

**Verify both baked SHAs first — this is the gate that costs the most time.**
`GET /health/version/` on 18081 (ref) and 18082 (cand) must equal the shas the
issue names. A ref left on an older master renders a different version string in
the footer, and that shows up as `line N` + `line N+2` diffs on **every** HTML
probe (the footer `href` line and the `vX.Y.Z` text line). That fingerprint is
not a behaviour change: rebuild `agent-ref` from the required base and re-apply
the tag before interpreting any report.

- Run the **noise floor** (ref vs ref) before trusting any report: zero diffs,
  no login errors, no skipped steps.
- Backend harness: `scripts/equivalence/README.md`. Frontend (six Playwright
  journeys): `scripts/equivalence/frontend/README.md`.
- Credential env names: `LS_AGENT_BASIC_{USER,PASSWORD}`,
  `LS_AGENT_{STAFF,TEAM_MANAGER,OFFICIAL}_{USER,PASSWORD}`, and for an M1-style
  round also `LS_AGENT_TEAM_MEMBER_{USER,PASSWORD}` +
  `LS_AGENT_OFFICIAL_UNLICENSED_{USER,PASSWORD}` and the ids
  `LS_AGENT_TEAM_MEMBER_TEAM_ID`, `LS_AGENT_TEAM_MANAGER_TEAM_ID`,
  `LS_AGENT_M1_PLAYER_ID`.
- Only run ref-vs-cand and post PR comments after the coordinator supplies the
  final heads and per-PR `--intended` scopes.

### Exact recipe (backend, verified 2026-12-08)

The harness must be the **L1 top's** copy, not the cand image's: only the stack
branch that carries `scenarios_m1.py` + `intended-m1.json` can run `--intended`.
A master-based cand image has neither.

**Run it on the stage HOST, not inside the app container.** The stage containers
are capped at 512 MB (`mem_limit=536870912`); the full runner (69 probes + 12
write scenarios, two sessions per role) exceeds that and the container OOM-kills
it. The symptom is a bare `Killed` in the log, or a zero-byte log when it was
started with `docker exec -d` (which also dies with the SSH session). The noise
floor alone fits, so a passing selftest is no proof the container can run the
real thing. The host has python3 (3.14) and reaches the tunnels.

```bash
# STAGE=<host>   (alphavps while it is the stage, servyy-test.lxd otherwise)
# 1. extract the harness from the stack head that owns it, into a host dir
git archive <stack-head-sha> scripts/equivalence | tar -x -C /tmp/harness
tar -cf /tmp/harness.tar -C /tmp/harness/scripts/equivalence .
cat /tmp/harness.tar | ssh $STAGE 'cat > /tmp/harness.tar'
ssh $STAGE 'mkdir -p ~/harness && cd ~/harness && tar -xf /tmp/harness.tar &&
  sed -i "s/timeout: int = 60/timeout: int = 120/" transport.py'

# 2. a 0700 runner script holding the role credentials (they are NOT in any
#    container environment), modes: selftest | run1 | run2
cat > ~/harness/run.sh <<'EOF'
#!/bin/bash
set -uo pipefail
export LS_AGENT_BASIC_USER=... LS_AGENT_BASIC_PASSWORD=...
export LS_AGENT_STAFF_USER=... LS_AGENT_STAFF_PASSWORD=...
# ... all roles and ids
REF="https://<ref-tunnel>"; CAND="https://<cand-tunnel>"
cd ~/harness
case "$1" in
  selftest) python3 selftest.py --url "$CAND" --username "$LS_AGENT_BASIC_USER" --password "$LS_AGENT_BASIC_PASSWORD" ;;
  run1) python3 runner.py --ref "$REF" --cand "$CAND" --username "$LS_AGENT_BASIC_USER" --password "$LS_AGENT_BASIC_PASSWORD" --manifest manifest.json --intended intended-m1.json --report ~/harness/w1-run1.md ;;
  run2) python3 runner.py --ref "$REF" --cand "$CAND" --username "$LS_AGENT_BASIC_USER" --password "$LS_AGENT_BASIC_PASSWORD" --manifest manifest.json --report ~/harness/w1-run2.md ;;
esac
EOF
chmod 700 ~/harness/run.sh
ssh $STAGE '~/harness/run.sh run1'
# expect for run 1: every intended-m1 step seen, no unexplained diff
# expect for run 2: zero diffs
```

- Use the **public tunnel URLs**: `http://localhost:1808x` is the host's loopback
  bind and is refused from inside the stage containers.
- **From the stage host**, the tunnel TLS relay is flaky for python urllib
  (`SSL: UNEXPECTED_EOF_WHILE_READING`, ~7 of 10 requests failed) while curl
  works. Talk to the same nginx proxy on `http://127.0.0.1:1808x` instead and
  make the cookie jar send the Secure session cookies over http
  (`DefaultCookiePolicy.return_ok_secure` → `True` in the harness copy). Django
  still sees `X-Forwarded-Proto: https`, so nothing else changes. Host-side copy
  only - never a PR branch.
- **A cand image with new migrations** (e.g. L2's `access`) starts fine but
  errors on the first access query until they are applied:
  `docker exec ls_agent_stage.cand python manage.py migrate`, then
  `migrate --check` must exit 0. The migrations are additive, so ref is
  unaffected by their presence.
- **Quoting**: `docker exec … bash -c "…"` through `ssh` mangles nested
  quotes (this bit me repeatedly). Prefer writing a script file and copying it.
- `docker exec … python manage.py shell -c "…"` has the same problem: write a
  `.py` file, `docker cp` it, then `docker exec … python manage.py shell < file.py`.
- If you must run inside the container, `docker cp` keeps `1001:1001` and drops
  the directory's exec bit (`Permission denied`): `chmod 755` the directory,
  `chmod 644` the `*.py`, and write reports to `/app/reports` (`/tmp` is not
  writable by the container user).
- Restore `agent-candidate` to master when the runs are done.

### Cleaning the stage DB between rounds

Runs create `Equivalence <run-id>-ref|cand` gamedays in the shared DB and they
accumulate (1800+ after a handful of rounds), which makes the anonymous gameday
list shift between the two reads. Delete them - **not** `ls.db.sync`, which
would also wipe the harness accounts:

```python
from django.db import transaction
from gamedays.models import Gameday
from gameevents.models import GameEvent

tagged = Gameday.objects.filter(name__startswith="Equivalence ")
with transaction.atomic():
    remaining = GameEvent.objects.filter(game__gameday__in=tagged)
    while True:  # the event log is append-only with a self-PROTECT:
        referenced = GameEvent.objects.filter(undo_of__in=remaining).values_list("undo_of", flat=True)
        leaves = remaining.exclude(pk__in=referenced)  # a correction keeps its target
        if not leaves.count():
            break
        leaves.delete()
    tagged.delete()
```

Then re-run the noise floor (ref vs ref) - it must still be zero.

## Keeping a wave fast

Measured on a W3 wave (2026-12-10): one lane cycle is ~20 min - build ~25%,
cand pickup ~12%, harness run ~55%, report ~5%. The cuts that lose no evidence:

- **Skip a lane with no HTTP surface.** If the diff only adds a management
  command (or docs/tests), it cannot change any probed response; say so in the
  report instead of running.
- **Reuse the running candidate when the head has not changed** since the last
  run, and the noise floor is already proven for that host/version.
- **Trigger the updater after a build** instead of waiting up to 5 min for the
  timer: `ssh <stage> systemctl start ls-agent-cand-update`.
- **One noise floor per host and ref version**, not per run.
- **Never re-run for an OOM**: check the caps first. `/api/snapshot/` needs
  ~450 MB in the backend worker.
- Builds are cached: a build on an unchanged base is ~3.5 min, a cold one ~7.5.

## Authoritative docs (read before improvising)

- `dachrisch/servyy-container`: `ansible/plays/roles/ls_agent_stage/` (role,
  templates, git-crypt secret), `ansible/plays/leaguesphere.yml` (tag wiring),
  `docs/leaguesphere-environments.md` § *Agent stage (Phase 0c,
  leaguesphere#2536)* (runbook: service table, apply, migrate check, route
  harvesting), `history/2026-11-25_phase0c-agent-stage.md`,
  `history/2026-11-26_agent-stage-frontend-static.md`.
- This repo: `docs/topics/planning/history/2026-11-25-phase0-plan.md` §3 Layer
  0c (spec and infra requirements), `scripts/equivalence/README.md`,
  `scripts/equivalence/frontend/README.md`, `.github/workflows/deploy.yaml`,
  `docs/topics/deployment/infrastructure-policy.md`.

## Troubleshooting

- **Seed guard fails on a fresh clone** → copy the named canonical
  `ansible/plays/vars/.<name>` seed files from the owning checkout; never
  generate new ones. Known trap (2026-12-08): `.moodle_db_root_password` is
  referenced at `vars/secrets.yml:326` but exists in **no** checkout and is
  consumed by **no** role, so `--tags ls.agent.stage` aborts on a Moodle seed it
  cannot use. Creating that one file (random 32ch) is what unblocks it; never
  reach for `-e secret_seed_guard_allow_generate=true`, and say so in the report
  so a canonical value can be restored from Vaultwarden.
- **`ls_db.sync` dies with "No end of json char found" / a truncated module
  result** → the ~400 MB dump does not fit the module result channel. Stream it
  yourself (`mariadb-dump | gzip | ssh | mariadb`) and record that in the report.
- **`scp` to the stage host fails with "Connection closed"** → fall back to
  `cat file | ssh $STAGE 'cat > file'`; `ssh` itself works.
- **`docker exec` or the harness dies with `Killed` / exit 137** → the stage
  containers are capped (512m on servyy-test, 350m on alphavps) and the harness
  needs more: run it on the host (`~/harness`), never inside the app container.
- **Every `become_user: leaguesphere` task fails with EACCES on a fresh host** →
  the jail home is 0750 root:root (controller umask); `ls_setup` sets it 0755.
- **Non-root `git fetch` on the stage host fails reading `/etc/ssh/ssh_config`** →
  a leftover `ssh_config.d/99-dr-storagebox.conf` at mode 600; chmod 644.
- **`ansible.builtin.git` fails updating a shallow tag checkout** (`'NoneType'
  object has no attribute 'startswith'`, ansible-core 2.22) → drop `depth: 1`.
- **`ls.agent.stage` fails on `migrate --check`** → a candidate carrying new
  migrations (e.g. L2's `access/migrations/*`) cannot pass the role's assert.
  Re-apply the tag while `agent-candidate` points at a migration-compatible
  image (master), *then* move cand by building; the timer does not re-run the
  assert.
- **`ls_agent_stage` role not found** → wrong checkout (personal fork); use
  `dachrisch/servyy-container`.
- **ref still reports an old SHA** → the `agent-ref` image was not rebuilt or
  the stage tag was not re-applied; check both.
- **cand still stale** → check `ls-agent-cand-update.timer` and the pulled
  image, allow ~5 min; do not re-run Ansible for cand.
- **Every HTML probe diffs at `line N` / `line N+2`** → ref and cand disagree on
  the version footer, i.e. ref is on the wrong commit. Not a behaviour diff.
- **`Permission denied` running the harness from `/app`** → `docker cp` dropped
  the exec bit on `scripts/equivalence` and the copied files are `1001:1001`;
  `chmod 755` the directory, `chmod 644` the `*.py`.
- **`Connection refused` on `http://localhost:1808x`** → inside the container
  that port is not bound; use the public tunnel URL.
- **`docker exec` results vanish with exit 137** → the long run was killed with
  the SSH session or OOM-killed by the container's 512 MB limit. Start it
  detached on the host, or run it on the host (see the recipe).
- **A docs/tooling branch fails only `check_version_sequence`** → it was cut
  from a stale local `master`; the check compares the manifest against
  `origin/master` (`manifest is '6.7.3' but origin/master is '6.9.15'`). Fetch
  and rebase onto `origin/master`; the content is unrelated to the failure.
- **An L2-top run shows `m1-draft-hidden:draft-list: $.count` alone** → shared-
  database artifact: the scenario creates one gameday per side in the same DB,
  so the anonymous list total differs by one between reads. No `$.results*`
  entry differs, so it is not a visibility change.
- **`pgrep -f runner.py` always says STILL_RUNNING** → the check's own command
  line contains the pattern. Use `ps -eo pid,cmd | grep "runner.py" |
  grep -v grep`.

## Stage accounts: what survives what

| Account | Created by | Survives `ls.agent.stage` | Survives `ls_db_sync` |
|---|---|---|---|
| `agent_staff`, `agent_team_manager`, `agent_official` | role, from git-crypt secret | yes (re-provisioned) | no |
| anything made ad hoc with `manage.py shell` | you | yes | **no** |

An account that a run needs must go into
`roles/ls_agent_stage/templates/create_harness_users.py.j2` **and** the secret
file, otherwise the next DB re-clone silently removes it and its password exists
only in the chat that made it. The 2026-12-08 C-8 accounts
(`agent_team_member`, `agent_official_unlicensed`) were created ad hoc and are
still owed that promotion.

## Data-model traps when seeding harness accounts

- `UserProfile`, `UserPermissions`, `Permissions`, `Team`, `Person` live in
  **`gamedays.models`**, not `accounts.models`. `accounts.models` is empty.
- There is **no `Teammanager` model**. "Is a team manager" means a
  `UserPermissions` row with `permission.name == "Teammanager"`; a *team member*
  is a user with `UserProfile.team` set and **no** such row.
- `Official` has **no** `.user` and no `licensehistory_set`. Link officials to
  people by `Official.external_id` (the Moodle user id) and read licences with
  `OfficialLicenseHistory.objects.filter(official=...)`;
  `valid_until()` is `created_at + 1 year`.
- **The officials sign-up flow is Moodle-gated.** It reads only the session key
  `moodle_logged_in_user` (`officials/identity.acting_official_id`), so a Django
  login **cannot** reach signup, the D43 window or the D47 licence refusal —
  those steps only hit the redirect back to `/officials/login/`. The sign-up
  *list* additionally restores an `officials_remember` cookie, but the shipped
  transport does not inject one. Expect "declared but not seen" for those M1
  steps with plain harness accounts and say so instead of widening the report.
