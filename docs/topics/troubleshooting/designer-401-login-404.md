# Designer: an expired session lands on a 404 login page

## Symptom

A designer tab that was left open (over a deploy, or a long idle period) stops
working and the browser ends up on **`/accounts/login/` with the football
"404 — Spielzug incomplete" page**. The address bar shows `/accounts/login/`,
not the design URL, so it looks like the designer itself is gone. Logging in
again from another tab and reloading works.

## Why it happens

The designer is a static React bundle served by Django, so **it cannot know
the server's routes by itself**. Before the fix, both API clients redirected
an expired session to a hard-coded path:

```ts
window.location.href = '/accounts/login/';   // designerApi.shared.ts / gamedayApi.shared.ts
```

The URLconf only ever served `/login/` (`LOGIN_URL = "login"`), so the
hard-coded path was a route that does not exist: the first API call answered
`401`, the handler navigated, and the server answered `404`.

Measured on prod (issue #3021):

- `GET /login/` → **200**
- `GET /accounts/login/` → **404**

The page itself was always served correctly, and an anonymous request for
`/gamedays/gameday/design/` still redirects to `/login/?next=…` as it should.
Only a session that expires *while the bundle runs* hit the bad path.

## What to do

1. Log in at `/login/` and open the designer again — nothing is lost, the
   draft lives in the gameday's designer state.
2. If a bookmark or an old link still points at `/accounts/login/`, it now
   redirects (302) to `/login/` with `?next=` preserved, so it heals instead
   of dead-ending.

## The rule this encodes

**Static bundles take auth URLs from the server, never hard-code routes.**
The designer index template injects `{% url 'login' %}`:

```html
<script>window.__LS_LOGIN_URL__ = "{% url 'login' %}";</script>
```

Both shared clients read it (`loginUrl()` in `src/api/apiSupport.ts`), with
`/login/` as the fallback for runs without the template. Two tests keep the
two sides in step:

- `gameday_designer/tests/test_integration.py` asserts the index carries
  `reverse("login")` and that it is `/login/`,
- `src/api/__tests__/*-shared.test.ts` assert the fallback constant is
  `/login/` and that an injected value wins.

When adding another auth-related URL to any SPA on this project, follow the
same shape — inject it from the template, keep a fallback, and pin both in
tests.

## Related

- [Gameday Designer](../features/gameday-designer.md) — the feature overview
- [Scorecard v2: stale build after a deploy](./scorecard-v2-stale-build.md) —
  another "an open tab outlived the server" failure
