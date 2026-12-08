---
name: agent-stage
description: Use whenever LeagueSphere work touches the agent stage or its equivalence baseline — re-applying the ls.agent.stage Ansible tag, moving the ref/cand images, reading /health/version/ from either side, the opentunnel routes, harness accounts/credentials, or asking another host to run the stage. Codey/opencode-server agents cannot reach the LXC stage; only the laptop can. Consult this before running or requesting ANY stage operation.
type: skill
---

# Agent stage (servyy-test.lxd)

A long-lived prod-clone deployment used to prove, by diffing ref vs cand, that a
Phase refactor behaves exactly like the code it replaces. It lives on the LXC
host **`servyy-test.lxd`**, reachable by SSH from the **laptop only**. Agents
running on the opencode/codey server must request stage operations from a laptop
agent; they cannot do them directly.

## What is running where

| Service | Image | How it changes |
|---|---|---|
| `ls_agent_stage.ref` | `leaguesphere/backend:agent-ref` | Built from the phase **base commit**; moves only when the image is rebuilt and `ls.agent.stage` is re-applied |
| `ls_agent_stage.www-ref` | `leaguesphere/frontend:agent-ref` | Same base commit as ref, rebuilt with it |
| `ls_agent_stage.cand` | `leaguesphere/backend:agent-candidate` | `ls-agent-cand-update.timer` pulls a new image every ~5 min, health-gated |
| `ls_agent_stage.www-cand` | `leaguesphere/frontend:agent-candidate` | Same timer, one compose operation |
| `ls_agent_stage.proxy` | nginx basic auth | Loopback ports 18081 (ref) / 18082 (cand) |

Both backends read and write **the same database**. Basic auth user/password,
harness account credentials and htpasswd hash live in the git-crypt file
`ansible/plays/roles/ls_agent_stage/vars/secret_agent_stage.yaml` in
`dachrisch/servyy-container`. Public opentunnel routes (not secrets — they are in
CT logs):

- ref: `https://4c674588450f112f.tqmkqsd5pajm.opentunnel.xyz` → `127.0.0.1:18081`
- cand: `https://12b40f208cf3024f.tqmkqsd5pajm.opentunnel.xyz` → `127.0.0.1:18082`

Confirm the live routes with `opentunnel route list` on the stage host rather
than trusting remembered URLs.

## Host capability matrix

| Need | Laptop | codey / opencode server |
|---|---|---|
| SSH / LXC access to `servyy-test.lxd` | YES (`ssh servyy-test.lxd`) | NO — do not attempt |
| Run `./servyy-test.sh --tags ls.agent.stage` | YES | NO — ask a laptop agent |
| Add/list opentunnel routes | YES | NO |
| Read harness credentials | Git-crypt key sits in the local fork's `.git/git-crypt/keys/default`; unlock a canonical clone | Decrypted checkout at `/root/dev/dachrisch/servyy-container/.../secret_agent_stage.yaml` |
| Build/push agent images | `gh workflow run` with repo scope | `gh workflow run` with repo scope |
| Run equivalence harness | Python + Playwright + Chromium available | Python + Playwright + Chromium available |

## Rules that prevent incidents

- Use **only** `--tags ls.agent.stage`. Never run `ls.db.sync` (it re-clones the
  stage DB and deletes the harness accounts) or `ls.app.stage` mid-phase.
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

```bash
# 1. extract the harness from the stack head that owns it
git archive <l1-top-sha> scripts/equivalence | tar -x -C /tmp/harness
tar -cf /tmp/harness.tar -C /tmp/harness/scripts/equivalence .

# 2. put it in the CAND container (docker cp keeps 1001:1001 and drops the
#    directory's exec bit -> "Permission denied" unless you chmod)
scp /tmp/harness.tar servyy-test.lxd:/tmp/
ssh servyy-test.lxd 'docker cp /tmp/harness.tar ls_agent_stage.cand:/tmp/ &&
  docker exec -u root ls_agent_stage.cand bash -c "cd /app/scripts/equivalence &&
    tar -xf /tmp/harness.tar &&
    sed -i \"s/timeout: int = 60/timeout: int = 120/\" transport.py &&
    mkdir -p /app/reports && chown django:django /app/reports &&
    find /app/scripts/equivalence -maxdepth 1 -name \"*.py\" -exec chmod 644 {} \; &&
    chmod 755 /app/scripts/equivalence"'

# 3. noise floor — against the PUBLIC tunnel, never http://localhost:1808x
#    (that is the host's loopback bind and is refused from inside the container)
docker exec -e LS_AGENT_BASIC_USER=... -e LS_AGENT_BASIC_PASSWORD=... ... \
  ls_agent_stage.cand bash -c 'cd /app && python scripts/equivalence/selftest.py \
    --url https://<ref-tunnel> --username $LS_AGENT_BASIC_USER \
    --password $LS_AGENT_BASIC_PASSWORD'
# expect: "PASS: ref vs ref produced zero diffs", no skipped probes

# 4. the run
docker exec <same -e block> ls_agent_stage.cand bash -c 'cd /app && \
  python scripts/equivalence/runner.py \
    --ref https://<ref-tunnel> --cand https://<cand-tunnel> \
    --username $LS_AGENT_BASIC_USER --password $LS_AGENT_BASIC_PASSWORD \
    --manifest scripts/equivalence/manifest.json \
    --intended scripts/equivalence/intended-m1.json \
    --report /app/reports/run1.md'
```

- `/tmp` inside the container is **not** writable by the `django` user: write
  reports to `/app/reports` (created + chowned above) and read them back with
  `docker exec ... cat`.
- Credentials must be passed per `docker exec -e`; they are **not** in the
  container environment.
- `docker exec ... python manage.py shell -c "…"` mangles nested quotes over
  ssh: write a `.py` file, `docker cp` it, then
  `docker exec … python manage.py shell < file.py`.
- Restore `agent-candidate` to master when the runs are done.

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
  the SSH session. Start it detached inside the container
  (`nohup … > /app/reports/run.log 2>&1 &`) and read the log/report after.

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
