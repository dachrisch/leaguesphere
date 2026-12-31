# scorecard/ — AGENTS.md

> Module guide. For repo-wide commands, testing setup, and deployment policy see the
> [root AGENTS.md](../AGENTS.md).

## Purpose

The legacy scorecard app was **removed on 2026-12-30**
([sunset record](../docs/topics/features/legacy-app-sunset.md)). The field app
is [scorecard_v2](../scorecard_v2/AGENTS.md).

What remains here is the Django app shell with redirect-only URLs:

- `urls.py` — `/scorecard/` (`scorecard-home`) and the retired `/scorecard/v1/`
  (`scorecard-v1-home`) both 302 to `scorecard-v2-home`, keeping the query string.
- `apps.py` / empty `models.py` / `admin.py` keep the app installed; there is
  no frontend, template, static asset, locale catalog or API here.

Do not add domain models, views or frontend code here; extend
[scorecard_v2](../scorecard_v2/AGENTS.md) or the gamedays API.
