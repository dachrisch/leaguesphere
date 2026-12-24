# Legacy scorecard and liveticker sunset

The v2 apps are the default. The old JavaScript/Redux apps stay available as a
fallback until they are removed.

| URL | Serves |
|---|---|
| `/scorecard/`, `/liveticker/` | 302 to the v2 app, query string kept |
| `/scorecard/v2/`, `/liveticker/v2/` | the default apps; these addresses do not change (PWA scopes, shared links, installs) |
| `/scorecard/v1/`, `/liveticker/v1/` | the old apps, with a sunset notice and `noindex` |

The redirects are temporary on purpose: browsers cache a 301, which would make a
rollback ineffective on field devices.

## Rollback

- **Liveticker:** set `LIVETICKER_V2_ENABLED=false`. `/liveticker/`, the header
  link and the gameday links lead to the old app again. The flag defaults to
  `true`; the compose files also set it explicitly.
- **Scorecard:** use `/scorecard/v1/` for the affected game. Both apps write the
  same rows. There is no flag.

## Passcheck login

Passcheck used the old scorecard as its login page: an expired Knox token (401)
opened `/scorecard/`, which issued a new one. Scorecard v2 uses the session and
issues no token, so passcheck now drops the stale token and opens
`/login/?next=/passcheck/`. Its API accepts the session.

## Differences to know

- Scorecard v2 needs a login through `/login/` (or Moodle for referees); the old
  app has its own login form.
- Liveticker v2 has no league filter: an old `?league=` link without a gameday
  opens today's ticker. `?gameday=` and `?game=` links still reach their target.

## Removing the old apps

Do this once gamedays have run without anyone needing `/v1/`:

1. Redirect the `v1/` routes to v2 and delete `ScorecardView`, `LivetickerView`,
   their templates and their entries in `scripts/view_actions_allowlist.txt`.
2. Delete `scorecard/src`, its Vite/npm files and statics, and the legacy
   `liveticker/src` files outside `src/v2` with `vite.config.mjs`. Keep the
   `liveticker` Django app: it owns the API, calendar, push and v2 views.
3. Remove `LIVETICKER_V2_ENABLED` with its legacy branches in
   `liveticker/urls.py` and `liveticker/service/today_status.py`, the compose
   files and the test pin in `conftest.py`.
4. Move `gameday_designer/tests/e2e/test_designer_scorecard_flow.py` to v2; it
   still drives the old scorecard.
5. Drop the `scorecard` build from CircleCI, the GitHub workflows,
   `container/nginx.Dockerfile`, `container/start_dev_server.sh`, Dependabot and
   the scope mapping, plus the old `liveticker.js` checks.
6. Re-record the liveticker shell probes in `scripts/equivalence/` (they request
   `/liveticker/?gameday=…`, which now ends at v2) and the tutorial storyboards.
