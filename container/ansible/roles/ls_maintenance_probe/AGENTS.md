# ls_maintenance_probe — hourly maintenance/games probe

Pushes two metrics to Pushgateway: whether the site is in maintenance mode and
whether games are currently active/blocking. Grafana alerts on them.

## When it runs

Opt-in: `--tags ls.maintenance.probe` **and**
`-e ls_maintenance_probe_enabled=true` (default false, so an unfiltered deploy does
not add the timer).

## What it changes

- `{{ remote_user_home }}/.backup-scripts/ls-maintenance-probe.sh` (from
  `templates/ls_maintenance_probe.sh.j2`).
- `ls-maintenance-probe.service` + `.timer` (hourly) in the operator's systemd
  scope.

## Verify

```bash
ssh <host> 'systemctl --user list-timers --all | grep ls-maintenance-probe'
ssh <host> 'curl -s localhost:9091/metrics | grep leaguesphere_maintenance'
```

## Pitfalls

- The probe targets `https://leaguesphere.app` by default; override with
  `-e ls_maintenance_probe_url=…` when pointing it at stage.
- Pushgateway merges POSTs, so a retired metric can linger. The probe uses PUT
  (replace) since 2026-09, which is why a missing series means "not pushed", not
  "stopped working".
