# share/ — AGENTS.md

> Module guide. For repo-wide commands, testing setup, and deployment policy see the [root AGENTS.md](../AGENTS.md).

## Purpose
Public, cross-origin **embeddable widget** so clubs can show LeagueSphere fixtures,
results, live scores and standings on their own websites with one `<iframe>`. No relay
server, no API key.

## Role in the system
- Django app serving a frameable iframe document, a normal (frames-denied)
  generator page and a small React/Vite frontend (this directory).
- The widget reads **only** the public API, `/api/snapshot/`
  ([gamedays](../gamedays/AGENTS.md); contract:
  [snapshot-v1](../docs/topics/features/public-api/snapshot-v1.md)): one request per
  view with `include=games,teams` plus `standings` or `live`. Keep it that way:
  the widget doubles as the reference consumer of the public API.
- The generator (`/share/`, a LeagueSphere page) may use internal endpoints
  (`/api/teams/`, `/api/seasons/`) for its pickers.
- Framing is relaxed only for `/share/widget/`; CORS is open only on the snapshot.

## Key files
- `views.py` — `FrameableTemplateView` adds `Content-Security-Policy: frame-ancestors *`
  and exempts the response from `X-Frame-Options`. Only the widget view may be framed;
  the generator is a plain `TemplateView` (keeps `X-Frame-Options: DENY`).
- `urls.py` — `/share/` (generator) and `/share/widget/` (iframe document).
- `templates/share/` — standalone templates (no `base.html` chrome), reference the built
  bundles via `{% static %}`.
- `src/lib/` — pure logic: `params.ts` (URL config), `schedule.ts`, `table.ts`, `live.ts`,
  `teams.ts` (fan display composition from snapshot `display_name`/`display_badge`/
  `display_suffix`, #3267), `api.ts`, `embed.ts` (postMessage), `generator.ts`.
- `src/views/`, `src/components/`, `src/widget/`, `src/generator/` — React UI.
- `static/share/` — Vite build output (`widget.js`, `generator.js`, CSS); **gitignored**.

## Routes (`urls.py`)
- `GET /share/` → generator (`share-generator`)
- `GET /share/widget/` → iframe app (`share-widget`)

## Conventions & gotchas
- **Framing is the security boundary**: `frame-ancestors *` is applied *only* on the
  `/share/widget/` view. Never add it elsewhere; the generator, `/`, `/admin/` and the API
  must keep `X-Frame-Options: DENY` (asserted in `share/tests/test_framing.py`).
- **Stateless config**: all options are URL params (`t`, `view`, `color`, …). No stored
  per-team config; the widget only renders the configured teams.
- **Data freshness**: a snapshot scope is rebuilt at most every 30 s. The `live` view
  re-polls the snapshot every 60 s (with revalidation) only while a watched game is
  open today; do not poll faster.
- **Escaping**: never use `dangerouslySetInnerHTML`; React escapes API strings. `live_url`
  and `logo` are validated to `http(s)` in `params.ts`.
- The bundle is built (Vite) before Django serves it; run `npm --prefix share/ run build`
  locally, or the dev server / nginx image build does it.

## Tests
- Python: `DJANGO_SETTINGS_MODULE=league_manager.settings.test_sqlite .venv/bin/python -m pytest share -q`
- Frontend: `npm --prefix share/ run test:run`, plus `typecheck`, `eslint`, `build`.

## Verify

`npm run verify` runs `test:coverage`, eslint, typecheck/build where declared, and the
Phase 4 diff-scoped frontend branch gate for this app.

## i18n

- Frontend copy lives in `src/i18n/locales/{de,en}/<namespace>.json` (ls-i18n). German is
  the source language and the fallback; keep English filled and run
  `npm run i18n:check` (also part of `npm run verify`).
- Components read `t("ui:…")` from `useTranslation()`; tests keep the German default and
  an English test switches the language explicitly.
- Backend copy uses Django gettext with semantic keys in
  `locale/<language>/LC_MESSAGES/django.po`; update it with
  `python3 scripts/update_i18n_catalogs.py --app <app>`, never with `makemessages` by hand.
- Conventions: [ADR 0032](../docs/topics/architecture/adr/0032-i18n-strategy.md) and
  [ADR 0033](../docs/topics/architecture/adr/0033-i18n-catalog-keys.md).
