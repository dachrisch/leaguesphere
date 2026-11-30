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

- Run the **noise floor** (ref vs ref) before trusting any report: zero diffs,
  no login errors, no skipped steps.
- Backend harness: `scripts/equivalence/README.md`. Frontend (six Playwright
  journeys): `scripts/equivalence/frontend/README.md`.
- Credential env names: `LS_AGENT_BASIC_{USER,PASSWORD}` and
  `LS_AGENT_{STAFF,TEAM_MANAGER,OFFICIAL}_{USER,PASSWORD}`.
- Only run ref-vs-cand and post PR comments after the coordinator supplies the
  final heads and per-PR `--intended` scopes.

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
  generate new ones.
- **`ls_agent_stage` role not found** → wrong checkout (personal fork); use
  `dachrisch/servyy-container`.
- **ref still reports an old SHA** → the `agent-ref` image was not rebuilt or
  the stage tag was not re-applied; check both.
- **cand still stale** → check `ls-agent-cand-update.timer` and the pulled
  image, allow ~5 min; do not re-run Ansible for cand.
