# ls_demo — the public demo stack

Deploys `demo.leaguesphere.app`: pre-built images, the demo compose file, a
migration run, seed data and a snapshot.

## When it runs

`--tags ls.demo` (containers + env), `ls.demo.env` (env files only, dev copy).
The play invokes the role twice: once inside the jail with `deploy_containers:
true`, once on the dev checkout with `false`.

## Inputs

`vars/secret_demo.yaml` (tracked; config + `{{ leaguesphere.demo.* }}` refs — the
demo DB password and Django key come from Vaultwarden). An optional extra var
`ls_deploy_ref` (`-e ls_deploy_ref=<sha|ref>`) pins the demo sparse checkout to
that commit instead of the configured branch (`master`).

## What it changes

- `docker-compose.demo.yaml` stack (`leaguesphere-demo.demo-app`, `.www`,
  `.liveticker-stream`) from Docker Hub tags, not from a build.
- `ls.env.demo`, `docker.env` rendered into the demo container dir.
- Existing demo `media` named volume ownership repaired to `django:django`
  from a one-off root helper container after compose starts both the app and
  www containers sharing it (covers old root-owned volumes and files such as
  `feedback-2026-11-04`, while the app runs as uid 1000). The helper also
  writes a `.volume-initialized` sentinel so the non-empty volume is no longer
  re-initialised by older frontend images whose `/media` is root-owned.
- Django migrations, `seed_demo_data`, `seed_scorecard_demo`, then a DB snapshot.
  Ofelia inside the container re-runs the reset nightly (`entrypoint.demo.sh`).

## Verify

```bash
ssh <host> 'docker ps --format "{{.Names}}\t{{.Status}}" | grep leaguesphere-demo'
curl -s -o /dev/null -w '%{http_code}\n' https://demo.leaguesphere.app
```

## Pitfalls

- The demo DB is a real tenant (`db-nonprod`), not a throwaway: its credentials
  are vault items since 2026-12-10, and `db_tier` reads the same leaf.
- Demo images are built by the app's CI; a broken tag shows up here, not in this
  repo.
