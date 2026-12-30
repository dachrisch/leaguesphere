# Legacy scorecard and liveticker sunset

**Status: complete (2026-12-30).** The old JavaScript/Redux scorecard and
liveticker apps have been removed. The v2 apps are the only ones:

| URL | Serves |
|---|---|
| `/scorecard/`, `/scorecard/v1/`, `/liveticker/`, `/liveticker/v1/` | 302 to the v2 app, query string kept |
| `/scorecard/v2/`, `/liveticker/v2/` | the default apps; these addresses do not change (PWA scopes, shared links, installs) |

The redirects stay temporary (302) on purpose so field devices never cache a
permanent answer. Old links with `?gameday=` and `?game=` still reach their v2
path after the redirect; `?league=` without a gameday opens today's ticker.

## What was removed

- The Django v1 views (`ScorecardView`, `LivetickerView`) and their templates.
- The legacy `scorecard/src` React app and the legacy `liveticker/src` files
  outside `src/v2`, with their Vite/npm configs and built statics.
- `LIVETICKER_V2_ENABLED` and its legacy branches in URLs, the header status
  resolver, compose files and tests.
- The old scorecard build, CI jobs (`scorecard_js`, `e2e_scorecard`), image
  stages, Dependabot entry and scope-mapping rules.
- The designer-to-scorecard e2e flow now drives scorecard v2.

## Remaining compatibility notes

- Scorecard v2 needs a login through `/login/` (or Moodle for referees).
- Liveticker v2 has no league filter: an old `?league=` link without a gameday
  opens today's ticker.
- Passcheck accepts the session and drops a stale Knox token, opening
  `/login/?next=/passcheck/`.

The tutorial storyboards and equivalence probes now use the v2 paths.
