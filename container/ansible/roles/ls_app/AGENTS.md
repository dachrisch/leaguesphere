# ls_app — the LeagueSphere stacks

The workhorse: sparse-checkouts the app repo into the jail, renders the env files
and brings the compose stack up. It is invoked four times by the play — prod jail,
prod dev copy, stage jail, stage dev env copy — differing only in
`container_dir`, `ls_vars_file` and `deploy_containers`.

## When it runs

`--tags ls.app` (all four), or narrower: `ls.app.prod`, `ls.app.stage`,
`ls.app.env` / `ls.app.env.docker` / `ls.app.env.ls`, `ls.app.jail`,
`ls.app.current`.

## Inputs

- `vars/secret_main.yaml` / `vars/secret_stage.yaml` (tracked; config plus
  `{{ leaguesphere.* }}` refs from the Vaultwarden cache).
- The app repo itself: sparse checkout of `deployed/` + `container/`, branch from
  the vars file (`master`). An optional extra var `ls_deploy_ref` (`-e
  ls_deploy_ref=<sha|ref>`, passed by the leaguesphere deploy gate) pins the
  sparse checkout to that commit instead of the branch.

## What it changes

- `<container_dir>/.env`, `ls.env`, `ls.mail.env` (and `.staging` variants)
  rendered from `templates/docker.env.j2`, `templates/ls.env.j2` and
  `templates/ls.mail.env.j2`. `ls.mail.env` carries the mail settings
  (`NOTIFICATIONS_EMAIL_ENABLED`, SMTP credentials); it is read only by the
  `app` and `notifications` compose services, never by `db`.
- Existing `media` named volume ownership repaired to `django:django` from a
  one-off root helper container after compose starts both the app and www
  containers sharing it (the app runs as uid 1000 and cannot chown a root-owned
  volume). Docker initialises empty volumes from the mount point ownership in
  every image, and older frontend images had a root-owned `/media`; the helper
  also writes a `.volume-initialized` sentinel so the non-empty volume is no
  longer re-initialised on later container starts. New frontend images own
  `/media` as `1000:1000` as well.
- `docker compose` up for `leaguesphere` (prod) or `leaguesphere_stage` (stage),
  with `pull: always` unless `-e app_compose_pull=never`.
- Prod only: the DB-volume guard — if the database named in the vars is missing
  from `leaguesphere.db`, the stack is stopped, the `leaguesphere_mysql-data`
  volume is removed and the init script recreates it. Stage has no DB of its own
  (db-nonprod), so every DB task is gated on `ls_runs_own_db`.

## Verify

```bash
ssh <host> 'docker ps --format "{{.Names}}\t{{.Status}}" | grep leaguesphere'
ssh <host> 'curl -s -o /dev/null -w "%{http_code}\n" https://leaguesphere.app'
ssh <host> 'md5sum /var/jail/home/leaguesphere/container/deployed/.env'   # compare, never print
```

## Pitfalls

- `app_compose_remove_orphans: false` is set for stage on purpose: orphan removal
  once deleted the retired stage mysql container that was the rollback.
- `ls.env` is also the `db` service's `env_file`. Never add
  `MARIADB_AUTO_UPGRADE` there (2026-11-18 outage) — see `tests/ls_app_env`.
- Never put mail credentials in `ls.env`; the database container reads it.
  They belong in `ls.mail.env`, which only `app` and `notifications` read.
- `notifications_email_enabled` defaults to false: email stays off (deliveries
  are only recorded) until it is set explicitly (prod sets it true in
  `vars/secret_main.yaml`; stage stays off).
- Bind-mounted config dirs (`mysql-conf`, `dba`) are widened to `u=rwX,go=rX`
  because the pull runs with a `0027` umask and the containers drop
  `DAC_OVERRIDE`.
