# AGENTS.md

This file provides guidance to all autonomous agents working in this repository.

## Scope

`container/` is the deployment/infrastructure subdirectory of the **leaguesphere** monorepo (Django backend + several React micro-frontends). In this multi-repo session, only `container/` is checked out — the rest of the monorepo (`league_manager/`, `gamedays/`, `gameday_designer/`, etc.) is not present.

Several scripts here assume they run from inside a full leaguesphere checkout and `cd ..` to reach the repo root for that logic. That root doesn't exist in this session, so the non-`--demo` path of `start_dev_server.sh` will not work end-to-end here — read it before running, and prefer a full checkout (e.g. `/home/cda/dev/leaguesphere`) if you need the app-root behavior.

## What's here

- `app.Dockerfile` — multi-stage build for the Django backend (`uv`-managed venv, runs as non-root `django` user, healthcheck hits `/health/?format=json`).
- `nginx.Dockerfile` — builds static assets for the React micro-frontends (`liveticker`, `scorecard`, `scorecard_v2`, `passcheck`, `gameday_designer`, `journey_dashboard`, `share`, `help_chat`) plus Django's `collectstatic` output, then serves them via `nginx:stable`.
- `nginx.conf` / `nginx.staging.conf` / `nginx.demo.conf` — per-environment reverse-proxy config in front of the Django app. Identical except for the `upstream django` target (`app` / `staging-app` / `demo-app`), matching each environment's compose service name.
- `entrypoint.sh` — production container entrypoint; runs `manage.py migrate` only when `RUN_MIGRATIONS=true`.
- `entrypoint.demo.sh` — demo-environment entrypoint; once per UTC day (Ofelia) it drops and recreates the demo database with `reset_demo_database --recreate-database`, replays migrations, seeds with `seed_demo_data`, then adds today's scorecard gameday with `seed_scorecard_demo`. Recreates instead of flushing so data migrations (default `SiteConfiguration`, league tie-break steps/rulesets) are replayed. Regression tests: `tests/unit/test_entrypoint_demo.py`, `tests/league_manager/management/commands/test_reset_demo_database.py`.
- `healthcheck.sh` — nginx-side healthcheck: treats an HTTP 302 to `/maintenance/` as healthy, otherwise performs a real CSRF-cookie + login POST against `/login/`. It probes over plain HTTP but sends `X-Forwarded-Proto: https` so Django (stage/prod `SECURE_SSL_REDIRECT`) does not answer with a 301; the nginx confs conversely exempt its localhost requests from the `/login/` rate limit. Regression tests: `scripts/tests/test_container_healthcheck.py`.
- `spinup_test_db.sh` / `test_db_dump.sql` / `test_user.sql` — provisions the MariaDB test database used by the Django test suite, inside the `servyy-test` LXC container.
- `start_dev_server.sh` — bootstraps a full local dev environment (test DB, env vars, Python deps, optionally hot-reloading builds of the React apps).

## `deploy.sh`

Thin wrapper around the `deploy.yaml` GitHub Actions workflow. Translates the old CLI interface to `gh workflow run deploy.yaml` calls. No version bump logic — that lives in the workflow.

- `./deploy.sh stage [major|minor|patch]` — staging: bumps/creates an `-rc.N` prerelease.
- `./deploy.sh demo [major|minor|patch]` — demo: bumps/creates a `+demo.N` build-metadata suffix.

Runs on the current branch via GitHub Actions. It pushes a version-bump branch plus the deploy tag and opens the PR to `master` itself (the tag starts the CircleCI deploy; demo containers are swapped by the infra repo's `ls.demo` Ansible tag).

## Test DB & dev server gotchas

- `spinup_test_db.sh` talks to real infrastructure: it runs `~/dev/infrastructure/container/scripts/setup_test_container.sh`, then SSHes into `servyy-test.lxd` to start/recreate a `mysql` (MariaDB) Docker container there. `--fresh` destroys and reseeds it from `test_db_dump.sql`; without it, an existing DB is reused/restarted. This needs the LXC container reachable — don't assume it's unavailable without checking.
- `start_dev_server.sh --demo` skips all of that and uses SQLite instead (`DJANGO_SETTINGS_MODULE=league_manager.settings.demo`).
- `start_dev_server.sh --hot [app]` builds the React micro-frontends in watch mode instead of one-shot (apps: `gameday_designer`, `passcheck`, `liveticker`, `scorecard`, `scorecard_v2`, `journey_dashboard`, `share`, `help_chat`); omit `[app]` to watch all of them.

The global deployment-safety policy (test-first, no manual prod edits, Ansible-only infra changes) applies here — see the root AGENTS.md.


## CI scope (scoped CI)

Changes here run: **container/ build files trigger image builds; local-only helpers (deploy.sh, spinup_test_db.sh, dumps) are scope-excluded.** Scoping details: [Scoped CI](../docs/topics/deployment/scoped-ci.md).
