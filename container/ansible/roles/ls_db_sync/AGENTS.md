# ls_db_sync — prod → stage data

Copies the production database into stage, either as part of `--tags ls.app` or on
its own (`--tags ls.db.sync`), and installs the nightly timer that repeats it.

## When it runs

`ls.db.sync`, and implicitly `ls.app` / `ls.app.stage` (the role carries all
three tags).

## Sources (`ls_db_sync_source`)

- `local` (default on a host that runs prod): dump from the local
  `leaguesphere.db` container.
- `remote_prod` (default on a test host): read-only dump on the production host,
  fetched through the controller, imported here.
- `external`: legacy pre-cutover source, recovery only.

## What it changes

- Stage database: **drop and recreate**, then import the dump, then restart the
  staging app. Destructive to stage by design.
- A systemd **user** unit + timer (`ls-db-sync-nightly`) in the operator's scope,
  with a one-shot include for an immediate run.
- Refuses to run when the retired stage mysql container is running again (that
  container is the one-week rollback and must stay stopped).

## Verify

```bash
ssh <host> 'systemctl --user is-active ls-db-sync-nightly.timer'
ssh <host> 'docker exec leaguesphere_stage.staging-app python manage.py showmigrations | tail -3'
```

## Pitfalls

- The mask/stop tasks in the role only run when the nightly sync is being turned
  off; seeing them "skipping" in a normal deploy is expected.
- A run takes the stage database offline for its duration — do not run it during a
  stage demo.
