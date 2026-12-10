# ls_stage_restore — physical restore into stage (pre-cutover, currently unusable)

Copies a prepared `mariadb-backup` set into a throwaway MariaDB container, dumps
the app database from it and imports that into stage. It exists for the DR
rehearsal path, not for day-to-day work.

## Status: do not use after the WP-4 cutover

Stage moved to `db-nonprod.mariadb`; the `leaguesphere_stage.mysql` container this
role targets no longer exists. The role was deliberately left un-converted rather
than half-ported, and **running it now fails at its first `docker exec`** instead
of corrupting anything. The supported replacement is:

```bash
dbops restore <stage tenant> --from-physical <prepared mariadb-backup dir>
```

`dbops` refuses that today because the copy-back needs the target container
stopped; the Phase-4 rehearsal implements the stopped-target path. Until then a
physical restore into stage is a manual, documented procedure.

## When it runs (historically)

Opt-in: `--tags ls.stage.restore` **and** `-e ls_stage_restore_enabled=true`.
Defaults point at a recovery snapshot
(`ls_stage_restore_source_path: …/mysql-backup/current`,
`ls_stage_restore_source_db: web35_db8`).

## What it did

1. Validate the source is a real set (`mariadb_backup_checkpoints`).
2. Copy-back into a temp datadir via a throwaway MariaDB container
   (`ls-restore-tmp`), with ownership fixed.
3. Dump the app database from the temp container.
4. Drop and recreate the stage database, import the dump, restart the staging app.
5. Remove the temp container, temp datadir and dump.

## Verify (if it is ever revived)

```bash
ssh <host> 'docker logs leaguesphere_stage.staging-app --tail 20'
ssh <host> 'docker exec leaguesphere_stage.staging-app python manage.py showmigrations | tail -3'
```

## Pitfalls

- Never point it at production: the role assumes stage, and
  `ls_stage_restore_source_db` is a sanity check, not a guard.
- The temp dir must not overlap the live datadir; the role cleans it first for
  that reason.
- If you are reviving it, target the tenant on `db-nonprod` (via `dbops`), not a
  container that no longer exists.
