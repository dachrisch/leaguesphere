# i18n Stage QA matrix (Phase 5.3)

Evidence package for the language rollout QA (issue #2985, i18n Task 5.3).
Prepared on `i18n/5-3-language-setting-help` on 2026-12-19. The stage run has
**not** happened yet: it needs an approved stage deployment and a free stage
slot, so this document is the checklist to execute, not the signed-off result.

## Check codes

Every app is checked in **de** and in **en** for:

- **L** – `<html lang>` (or the SPA root's `lang`) matches the selected language.
- **S** – the language switcher is visible and marks the current language
  (Django header: **Deutsch** / **English** links; passcheck and scorecard v2:
  the shared **Sprache** / **Language** select; designer: the **DE** / **EN**
  globe menu).
- **M** – no mixed-language screen: every visible string is in the selected
  language, or is a documented fallback (missing translation falls back to
  German, which is a finding to report, not silently accepted).
- **C** – cookie persistence: `django_language` survives reload and app
  navigation, and a switch in one app changes the others.
- **E** – API error language: an error response (for example an unknown game id
  or an invalid pass) is rendered in the selected language.
- **P** – screenshot captured (stage only; attach to #2985, do not commit).

## Matrix

Tick each code per app and language. `☐` = not yet checked.

| Surface | Entry point | de | en |
| --- | --- | --- | --- |
| Login | `/login/` | ☐L ☐S ☐M ☐C ☐E | ☐L ☐S ☐M ☐C ☐E |
| Gameday list / detail | the gameday list (start page), one gameday | ☐L ☐S ☐M ☐C ☐E | ☐L ☐S ☐M ☐C ☐E |
| Passcheck | `/passcheck/` | ☐L ☐S ☐M ☐C ☐E | ☐L ☐S ☐M ☐C ☐E |
| Scorecard (legacy) | `/scorecard/v1/` | ☐L ☐S ☐M ☐C ☐E | ☐L ☐S ☐M ☐C ☐E |
| Scorecard v2 | `/scorecard/v2/` | ☐L ☐S ☐M ☐C ☐E | ☐L ☐S ☐M ☐C ☐E |
| Gameday Designer | `/gamedays/gameday/design/` | ☐L ☐S ☐M ☐C ☐E | ☐L ☐S ☐M ☐C ☐E |
| Liveticker | `/liveticker/v2/` | ☐L n/a-S ☐M ☐C ☐E | ☐L n/a-S ☐M ☐C ☐E |
| Share widget | `/share/` and the embedded widget | ☐L n/a-S ☐M ☐C ☐E | ☐L n/a-S ☐M ☐C ☐E |
| Help chat | the chat launcher on any page | ☐L n/a-S ☐M ☐C ☐E | ☐L n/a-S ☐M ☐C ☐E |
| Help pages | `/help/`, `/help/language-setting/` | ☐L ☐S ☐M ☐C ☐E | ☐L ☐S ☐M ☐C ☐E |
| Journey dashboard | `/gamedays/progress/` | ☐L n/a-S ☐M ☐C ☐E | ☐L n/a-S ☐M ☐C ☐E |

Surface notes:

- **S is n/a** on `share`, `help_chat`, `journey_dashboard` and the `liveticker`
  v2 shell: these surfaces have no in-app selector of their own; they follow
  the cookie set elsewhere.
- `passcheck` and `scorecard_v2` are standalone SPA shells: their **S** check is
  the shared in-app **Sprache** / **Language** select, not the Django header
  switcher.
- The help topic ships text-first: its screenshot is deferred to the stage-QA
  follow-up, once a stage build with the topic is deployed.

Scores: for each `M` finding record app, screen, the untranslated string and
whether it is a missing catalog entry or a hardcoded literal.

## Stage procedure

1. Deploy the branch chain to stage through the approved path (5.1+5.3 branch;
   no deploy has been run from this branch).
2. Open stage in a fresh browser profile, switch to **English** in the header,
   and walk the matrix app by app; repeat in a second profile for **German**
   (or switch back and clear the cookie).
3. For each app: check **L**, **S**, **M**, **C**, **E**, then capture **P**
   with headless Chromium:
   `chromium --headless=new --no-sandbox --disable-gpu --hide-scrollbars --window-size=1440,1000 --screenshot=<name>.png <url>`
   Name files `i18n-5-3-<app>-<lang>-<view>.png` and attach them to #2985.
4. Report every red or mixed-language finding on #2985 with the screenshot and
   the page URL before signing the matrix off.

## Local verification (done on this branch)

- `pytest league_manager/tests/test_help.py --ds=test_settings` – 32 passed
  (includes the new language-setting topic in German and English, `<html lang="en">`,
  and the getting-started cross-link).
- `pytest league_manager/tests/test_ai_readiness.py --ds=test_settings` – 40 passed
  (`llms-full.txt` lists the new topic).
- `black --check --fast league_manager/help/registry.py league_manager/tests/test_help.py` – clean.
- `python3 scripts/check_i18n_backend.py` – passed.

Still stage-only: every SPA screen in a real browser, cookie persistence across
apps, API error language, and all screenshots.
