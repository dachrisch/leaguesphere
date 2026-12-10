# ls_access — what the jailed user can run

Gives the jailed `leaguesphere` user a working toolchain: git (copied into the
jail, not installed on the host), its SSH key and `authorized_keys`, and a
world-writable `/tmp`.

## When it runs

**Untagged**, so only on an untagged full deploy — `--tags ls.app` does **not**
run it. That matches the pre-move behaviour; do not add a tag without checking the
infra wrapper's predicate.

## What it changes

- Downloads the host's git `.deb`, extracts it with `ar`/`tar` and syncs
  `usr/` into the jail. This is how a jailed user gets `git` without a package
  manager inside the chroot.
- Generates `ls.ssh_key_filename` (from `vars/secret_leaguesphere.yaml`) for
  `ls.user` and installs the public key in its `authorized_keys`.
- `chmod 1777 /var/jail/home/<ls.user>/tmp` (git and ssh need a writable `/tmp`).
- Jail ssh config (`tasks/jail_ssh.yaml`).

## Verify

```bash
ssh <host> 'sudo -u leaguesphere /var/jail/usr/bin/git --version'
ssh <host> 'sudo ls -l /var/jail/home/leaguesphere/.ssh/'
```

## Pitfalls

- The git extraction is version-coupled: the URL is derived from the host's
  installed git, so a host upgrade changes what lands in the jail on the next run.
- The key is generated once and kept; rotating it means replacing the file **and**
  the `authorized_keys` entry in the same run.
