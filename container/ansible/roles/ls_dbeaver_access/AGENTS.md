# ls_dbeaver_access — temporary database access

Restricted SSH tunnel accounts for DB access, the account the db-access sidecar
mints sessions with, the reaper that ends access on a clock, and the Vaultwarden
backup of the tunnel keys.

## When it runs

`--tags ls.dbeaver` (not part of `ls.app`). Tunnel definitions come from
`dbeaver_tunnels`, filtered by `inventory_hostname in item.hosts`.

## What it changes

- One `nologin` account per tunnel, an RSA key, `authorized_keys` with
  `restrict,port-forwarding` and `permitopen="127.0.0.1:<port>"` only.
- `sshd` `Match User` fragment (`dbeaver-<name>.conf`) forcing local forwarding.
- The sidecar's provisioning account and its env file.
- `ls-db-access-reap.service` + `.timer` (safety net that ends sessions).
- Pushes each tunnel key to Vaultwarden via the **infra** `vaultwarden` role —
  the only vault write this bundle performs. Needs `vw_master_password`.

## Verify

```bash
ssh <host> 'sudo sshd -T | grep -A2 "match user dbeaver"'
ssh <host> 'systemctl list-timers --all | grep ls-db-access-reap'
ssh <host> 'sudo -u <tunnel-user> ssh -o BatchMode=yes -p 22 localhost true; echo "expect failure"'
```

## Pitfalls

- `authorized_keys` is **not** exclusive by default. An earlier `exclusive: true`
  with a mistyped key filename locked every operator out until the key was
  restored from the vault; rotation passes `dbeaver_tunnel_keys_exclusive=true`
  explicitly.
- Do not add `command="/bin/false"`: DBeaver opens a session channel and the whole
  SSH connection dies mid-handshake. `restrict` + `nologin` is the restriction.
- The prod tunnel account name and the person are deliberately different: the
  tunnel carries no identity, the sidecar mints a per-session MySQL user.
