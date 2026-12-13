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

1. Log in at `/login/` — the redirect carries `?next=` back to the designer, so
   the page you lost comes back. Nothing is lost: the draft lives in the
   gameday's designer state.
2. If a bookmark or an old link still points at `/accounts/login/`, it now
   redirects (302) to `/login/` with `?next=` preserved, so it heals instead
   of dead-ending.

## The rule this encodes

**Static bundles take auth URLs from the server, never hard-code routes.**
The designer index template renders `{% url 'login' %}` into a page global:

```html
{% url 'login' as login_url %}
<script>window.__LS_LOGIN_URL__ = "{{ login_url|escapejs }}";</script>
```

`readLoginUrl()` in `packages/ls-client` reads it (`DEFAULT_LOGIN_URL` is the
fallback for runs without the template), and the designer's `loginUrl()` in
`src/api/apiSupport.ts` appends `?next=` back to the page whose session
expired, so signing in returns the user to the designer instead of
`LOGIN_REDIRECT_URL` (`home`). Three tests keep the sides in step:

- `gameday_designer/tests/test_index_login_url.py` decodes the rendered global
  and asserts it equals `reverse("login")`, and that it is `/login/`,
- `packages/ls-client/src/loginUrl.test.ts` covers the reader and the
  `/login/` fallback,
- `src/api/__tests__/*-shared.test.ts` assert a 401 lands on the injected
  route and on the `/login/` fallback, both with `?next=`.

The route travels as a plain global rather than as a `json_script` payload
read back through the DOM: CodeQL's `js/xss-through-dom` treats DOM text as
untrusted for a `location.href` assignment, and that two-hop flow is not worth
endorsing. When adding another auth-related URL to any SPA on this project,
follow the same shape — render it from the template, read it in `ls-client`,
keep a fallback, and pin all of it in tests.


## Related

- [Gameday Designer](../features/gameday-designer.md) — the feature overview
- [Scorecard v2: stale build after a deploy](./scorecard-v2-stale-build.md) —
  another "an open tab outlived the server" failure
