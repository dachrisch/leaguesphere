# LeagueSphere deploy bundle

Ansible play and roles that deploy LeagueSphere, kept in the app repo so the
application owns its deploy unit. The play itself still depends on vars that
belong to the infra controller.

## Running it

The controller must supply:

- `ls_infra_vars_dir` — the infra checkout's `ansible/plays/vars`. It provides
  `config.yml`, `default.yml`, `bootstrap.yml`, `db_tenants.yml`, the database
  version guard, and the deploy-key fallback.
- `ls_secrets_cache` — path to the rendered secret cache. Defaults to
  `~/.cache/leaguesphere/secrets.yml`.

```bash
ansible-playbook container/ansible/leaguesphere.yml \
  -e ls_infra_vars_dir=/path/to/servyy-container/ansible/plays/vars
```

## Secrets

`bin/secrets` renders this bundle's secrets from Vaultwarden through the
`vwsecrets` tool that lives in the infra controller checkout. That tool is
vendored and manifest-verified there; this repo only owns the contract,
`.vwsecret.yml`.

Requirements:

- `LS_INFRA_DIR` must point at the infra checkout's `ansible` directory.
- The Vaultwarden master password must be at `~/.ssh/vw.key`.

The app repo never stores a credential, and CI never resolves secrets. The
syntax check uses the placeholder vars and empty guard under `tests/infra-stub/`
so it needs no Vaultwarden access and no infra checkout beyond that stub.
