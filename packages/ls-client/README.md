# ls-client

Shared HTTP contract for LeagueSphere frontends. Phase 4 issue #2540.

This is deliberately **not** a component library and there is **no root
`package.json` / npm workspaces**. Apps consume it as a sibling `file:`
dependency:

```json
"ls-client": "file:../packages/ls-client"
```

The package publishes TypeScript source through its `exports` map; Vite and
Vitest consume it through npm's symlink. See
[ADR-0027](../../docs/topics/architecture/adr/0027-frontend-client-packaging.md)
for the spike result, the Docker/CI mechanics and the rollback.

## Layers

- **Layer 1 (this skeleton):** `snapshotUrl`, moved verbatim from
  `share/src/lib/api.ts` and re-exported there. Characterization tests pin every
  query parameter, ordering and encoding.
- **Layer 2:** typed `fetch` request core, one `LsApiError`, canonical `token`
  auth (`readToken`/`writeToken`/`clearToken`), 401 callback, 100% package
  thresholds and the diff-scoped frontend branch gate.
- **Layers 3–9:** one app per layer, each keeping the legacy client behind a
  one-line `USE_LS_CLIENT` switch. Each app reproduces its exact axios/fetch
  request signature (headers, credentials, CSRF, body serialisation) via a
  configured client instance.
- **Layer 10 (this removal):** legacy client and switch removal, canonical
  token key only, only after a documented prod soak. **MERGE ONLY AFTER PROD
  SOAK** — never merged by the implementing agent.

## Transport / auth / error decisions

- Transport is `fetch`, with **explicit** headers per consumer — library
  defaults are never relied on, because the Playwright equivalence journeys
  diff raw request signatures.
- The canonical token key is `token`. After the Layer 10 soak-gated removal, `readToken()` reads **only**
  `token`, `writeToken()` writes only `token` and `clearToken()` clears only
  `token`. There is no dual-read or dual-write.
- All migrated apps use one `LsApiError` internally; the small app-specific
  adapters that preserved older observable error shapes were removed from the
  migrated apps in Layer 10. Phase 5 moves the shared journey-event helper
  (`createTrackEvent`/`selectTrackEvent`) into this package; each app keeps a
  one-line switch and its original body as `trackEvent.legacy.ts`.

## Checks

```bash
npm --prefix packages/ls-client run test:coverage  # 100% branches, provider v8
npm --prefix packages/ls-client run typecheck
npm --prefix packages/ls-client run eslint
npm --prefix packages/ls-client run verify     # all of the above via scripts/verify_app.py
python3 scripts/tests/test_ls_client_packaging.py
python3 scripts/check_scope_coverage.py
```
