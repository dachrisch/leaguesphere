# help_chat — global in-app chat client

Frontend-only React/Vite app that renders the LeagueSphere help/copilot
launcher. It is built into Django static assets and mounted from
`league_manager/templates/base.html` on every page when `CHAT_AGENT_ENABLED`
is on (and not for `?isExtern` embeds). There is no Django app here: the API
lives in `league_manager/chat_agent/`.

## Function

- Floating launcher → responsive drawer on desktop, bottom sheet on mobile.
- Creates `POST /api/chat/conversations/` on the first message and reuses the
  returned conversation id for follow-ups (`.../<id>/messages/`).
- Stores **only** the conversation id in `sessionStorage` and restores history
  with `GET /api/chat/conversations/<id>/`.
- Polls `GET /api/chat/jobs/<id>/` with bounded exponential backoff, a
  timeout, and transient-network-error retries.
- "Neue Unterhaltung" closes the conversation (`.../<id>/close/`), clears
  local history and starts fresh. Closing the drawer keeps the conversation.
- Pending answers show the football spinner and cycling phrases.

## Key files

- `src/ChatWidget.jsx` — UI, conversation lifecycle, polling, accessible state.
- `src/api.js` — JSON/CSRF fetch wrapper; throws errors with `.status`/`.code`.
- `src/config.js` — reads endpoint templates from the Django mount, URL fill.
- `src/styles.css` — drawer/sheet, safe-area and reduced-motion styles.
- `src/__tests__/` — component and config tests.
- `vite.config.js` — IIFE build to
  `league_manager/static/league_manager/js/chat_agent.js`; Vite injects the
  imported CSS into that bundle.
- `league_manager/templates/includes/chat_launcher.html` — Django mount and
  `?v=` cache-buster.

## Build, test, lint

```bash
npm install
npm run test:run     # vitest + coverage
npm run eslint
npm run build        # commit the rebuilt static bundle
```

`npm run build` writes `emptyOutDir: false` into the shared static folder, so
never delete sibling bundles there.

## API contract and gotchas

- Do not invent endpoints or response fields; the backend is
  `league_manager/chat_agent/urls.py`.
- Only render links supplied by the API (`login_url`, `suggestions`). Never use
  `dangerouslySetInnerHTML`; model text is plain text.
- `GET /api/chat/conversations/<id>/` returns assistant turns with their stored
  `suggestions` and `login_url`, plus `pending_job` (`{job_id, state}` or
  `null`). Restoring a pending job resumes polling and shows the spinner.
- The API returns `202` + `job_id` for queued work. Ignore the placeholder
  `reply` in that response and show the pending spinner instead.
- Stage values: `queued`, `running`, `done`, `failed`, `cancelled`.
- Keep the `?v=` cache-buster on the script in the Django template in sync with
  the built bundle (CSS is injected from the same bundle).

## i18n

- Frontend copy lives in `src/i18n/locales/{de,en}/<namespace>.json` (ls-i18n). German is
  the source language and the fallback; keep English filled and run
  `npm run i18n:check` (also part of `npm run verify`).
- Components read `t("ui:…")` from `useTranslation()`; tests keep the German default and
  an English test switches the language explicitly.
- Conventions: [ADR 0032](../docs/topics/architecture/adr/0032-i18n-strategy.md) and
  [ADR 0033](../docs/topics/architecture/adr/0033-i18n-catalog-keys.md).
