# ls_setup — host prerequisites for the jail

Prepares the host so the jailed `leaguesphere` user can work: jail home
permissions, the `leaguesphere` group, docker access, and the docker socket inside
the jail.

## When it runs

`--tags ls.setup` (also selected by `ssh.jail`). Runs on every host that has
`services_enabled.leaguesphere` or `agent_stage`.

## What it changes on the host

- `/var/jail/home` → `0755 root:root`. The `ssh-chroot-jail` role creates it with
  the controller umask, which on a fresh host left it `0750`, and every
  `become_user: leaguesphere` task then failed with EACCES.
- group `leaguesphere`, `create_user` added to it; `create_user` removed from the
  jail group (an operator must not be jailed by accident).
- `leaguesphere` added to group `docker`.
- a systemd mount unit (from `templates/docker.mount.j2`) that bind-mounts
  `/run/docker.sock` into the jail as a **regular file**, plus the repair path for
  the boot race that leaves `/run/docker.sock` as a directory (systemd 257
  auto-creates a missing `What=` source): detect → stop `docker.socket` → remove
  the directory → recreate the mount point → start `docker.socket`.

## Verify

```bash
ssh <host> 'ls -ld /var/jail/home; id leaguesphere'
ssh <host> 'systemctl status "*docker.sock*" --no-pager | head'   # mount active
ssh <host> 'docker exec ls_agent_stage.cand docker ps >/dev/null && echo socket-ok'
```

## Pitfalls

- Never "fix" the mount by deleting the unit: the directory-as-socket bug returns
  on the next boot.
- The group juggling is deliberate; adding `create_user` back to the jail group
  locks the operator out of the host shell path the play uses.
