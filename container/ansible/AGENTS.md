# container/ansible — the LeagueSphere deploy unit

This directory **is** the LeagueSphere deployment. The infra repo
(`cda/servyy-container`) pins it with `kind: ansible` and runs
`leaguesphere.yml` as a second Ansible invocation; nothing here is app runtime
code (the Dockerfiles and compose files under `container/deployed/` are).

Read the per-role `AGENTS.md` before changing a role: each states what the role
touches on the host and how to verify it.

## Layout

```
leaguesphere.yml        the play (hosts: all, guarded by services_enabled)
service.yml (repo root) the manifest the infra loader reads (play, roles_path,
                        requires_roles, secrets_cache)
roles/ls_*/             nine roles, each with its own AGENTS.md
vars/ssh_jail.yaml      jailed user + the binaries/dirs the jail needs
vars/secret_leaguesphere.yaml   ls.user / ls.group / key filename
roles/*/vars/secret_*.yaml      app config + {{ leaguesphere.* }} refs (tracked)
.vwsecret.yml (repo root)       the 29 Vaultwarden leaves this bundle needs
bin/secrets             renders those leaves into a cache OUTSIDE the checkout
tests/                  template tests + a CI-only infra stub
```

## How it is invoked

```bash
# from cda/servyy-container
cd ansible && ./servyy.sh --limit servy.lehel.xyz --tags ls.app
```

The wrapper exports `LS_INFRA_DIR` and passes `-e ls_infra_vars_dir=…` and
`-e ls_secrets_cache=…`. The play loads infra-owned vars (`config.yml`,
`default.yml`, `bootstrap.yml`, `db_tenants.yml`) from that directory and the app
secrets from the cache; it never reads the infra `secrets.yml` (both files define
a top-level `leaguesphere:` map and `vars_files` replaces a key wholesale).

## Secrets

- No literal secret in this repo — it is public. `bin/secrets` resolves the
  `wanted:` list from Vaultwarden into `~/.cache/leaguesphere/secrets.yml`
  (mode 0600, outside the checkout), using the infra `vwsecret` tool via
  `LS_INFRA_DIR` and the API credentials from the infra `bootstrap.yml`.
- CI never resolves secrets. A rotated app secret needs no change here.
- The only vault **write** from this bundle is `ls_dbeaver_access`'s tunnel-key
  backup, through the infra `vaultwarden` role.

## Roles

| role | tag | one line |
|---|---|---|
| [ls_setup](roles/ls_setup/AGENTS.md) | `ls.setup` | jail user/group, docker group, the jail docker-socket mount unit |
| [ls_access](roles/ls_access/AGENTS.md) | *(untagged — full deploy only)* | git inside the jail, the LS SSH key, `/tmp` |
| [ls_app](roles/ls_app/AGENTS.md) | `ls.app*` | sparse checkout of the app repo into the jail, env rendering, compose |
| [ls_demo](roles/ls_demo/AGENTS.md) | `ls.demo` | the public demo stack, seed + snapshot |
| [ls_db_sync](roles/ls_db_sync/AGENTS.md) | `ls.db.sync` (also `ls.app`) | prod → stage dump + nightly timer |
| [ls_dbeaver_access](roles/ls_dbeaver_access/AGENTS.md) | `ls.dbeaver` | restricted SSH tunnel accounts, reaper timer, key backup |
| [ls_agent_stage](roles/ls_agent_stage/AGENTS.md) | `ls.agent.stage` | ref/cand stage behind basic auth (test hosts only) |
| [ls_maintenance_probe](roles/ls_maintenance_probe/AGENTS.md) | `ls.maintenance.probe` | hourly maintenance/games probe → Pushgateway |
| [ls_stage_restore](roles/ls_stage_restore/AGENTS.md) | `ls.stage.restore` | copy-back a mariadb-backup set into stage |

## Rules

- Keep the play's **static `roles:` list**. `include_role` does not propagate play
  tags to a role's tasks, so converting it would silently break `--tags ls.app`.
- Tags are the public contract (the infra wrapper decides whether to run the play
  by intersecting them with `--list-tags`). Renaming a tag changes how deploys
  are selected.
- Role `vars/secret_*.yaml` files are **tracked** and hold config plus
  `{{ leaguesphere.* }}` references only.
- Check mode is not usable here (`docker compose --dry-run` needs env files that
  `template` tasks skip; `ls_agent_stage` asserts on `.rc` of skipped commands).
  Rehearse with a real, tag-scoped run on a test host.
