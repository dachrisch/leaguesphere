# [0027] Shared frontend client packaging

## Status

**Accepted 2026-11-29** (roadmap decision §4.8 is final: "spike first, then a
`file:` dependency; packaging decision recorded"). Tracking issue: #2540.
Layer 1 of the Phase 4 stack (`phase4-packaging-spike`).

## Context

Ten HTTP client modules across seven frontends each hand-roll their own
request code, error shape and token handling; six more ad-hoc `fetch` calls
exist (SOLID scan F1/F2). Phase 4 introduces `packages/ls-client` as the single
HTTP contract. The first decision that had to be settled was *how* the apps
consume it, because the repo has no root `package.json` and no npm workspaces
(verified on `origin/master` at `2cdf68435`), frontends are built in one Docker
stage with seven one-level-deep `WORKDIR`s, and CI caches npm by
`<project>/package.json` alone.

Roadmap decision §4.8 and plan §17 P2/P0 constrain the answer: spike a `file:`
dependency first; the only permitted fallback is a stdlib sync script that
vendors a copy into each app, which would require user approval before Layer 2.
npm workspaces are explicitly out.

## Decision

- **Consume TypeScript source through an npm `file:` symlink.** Each consuming
  app declares exactly `"ls-client": "file:../packages/ls-client"`. No root
  `package.json`, no `workspaces` key, no prebuilt `dist/` step.
- `packages/ls-client/package.json` publishes source via an `exports` map with
  a `types` condition pointing at `./src/index.ts`. Vite/esbuild and
  `tsc --noEmit` follow the symlink to the real path; no
  `resolve.preserveSymlinks` override was needed.
- The frontend Docker image copies the package once:
  `COPY packages/ls-client /packages/ls-client` in the single `node-builder`
  stage, before all seven `npm ci && npm run build` blocks.
- Both GHA workflows add `packages/ls-client/package.json` **and**
  `packages/ls-client/package-lock.json` to `cache-dependency-path`. This keys
  the npm cache on the package's manifests, so a dependency change cannot reuse
  a stale cache entry; a source-only edit is safe because the dependency is a
  symlink to the live package, not a cached copy. The packaging smoke test
  asserts both paths are present. CircleCI's `node/install-packages` with
  `app-dir:` already receives a full checkout of the sibling package; the new
  scope rules route `packages/ls-client/.*` to all seven frontend jobs plus
  `run-images`.
- The package has its own vitest v8 config with 100% thresholds and its own
  typecheck/eslint scripts. It is tested standalone, not only through apps.

## SPIKE RESULT

`file:` **works** for source consumption in everything that can be executed in
this implementing container:

| Check | Result |
|---|---|
| `npm --prefix packages/ls-client run test:coverage` | PASS — 100% statements/branches/functions/lines |
| `npm --prefix packages/ls-client run typecheck` / `eslint` | PASS |
| `npm ci` in `share/` with the `file:` dep | PASS — `node_modules/ls-client` is a symlink to `../../packages/ls-client`; lockfile records `"link": true` |
| `npm --prefix share run test:run` | PASS — 134 tests (126 baseline + 8 characterization) |
| `npm --prefix share run typecheck` / `eslint` / `build` | PASS — Vite consumed the symlinked TS source unchanged |
| `python3 scripts/tests/test_ls_client_packaging.py` | PASS — all five packaging assertions |
| `python3 scripts/check_scope_coverage.py` | PASS (run after adding the scope rules) |

Not executable here (recorded honestly, not claimed): the Docker frontend image
build (no Docker CLI/socket in this container) and the Phase 3 agent-stage
Playwright/HTML/API equivalence (harness credentials live in git-crypt infra
secrets not available to this session). The exact commands for the user/infra
session are in the Layer 1 PR body. Their completion is a merge prerequisite in
the plan's exit criteria, not a blocker for writing Layers 2–9: every later
layer keeps a one-line rollback.

## Consequences

- Positive: one source of truth, no build step, no second package manager
  layout, per-app lockfiles keep working, ordinary CI cache keys stay valid.
- Negative: a stale npm cache could mask a dependency edit — mitigated by the
  cache-key change and the packaging smoke test. **Only `share` consumes the
  package at Layer 1**; all seven apps do so by Layer 9. The scope rules already
  route a package-only edit to every consumer job, so validation scales with
  migration.
- Rollback: **a full revert of Layer 1 is the only rollback.** `snapshotUrl`
  was moved into the package, not duplicated, so the re-export in
  `share/src/lib/api.ts` is a single selection point but **not** a runtime
  switch — flipping it alone cannot restore the old function. Layer 3
  introduces the genuine `USE_LS_CLIENT` switch (legacy client retained) for
  the rest of the app's client. A revert also restores the Dockerfile, both
  GHA cache keys and the scope rules. Note: `npm install` synchronised the
  stale `share/package-lock.json` root version `6.0.0 → 6.2.0` to match
  `share/package.json`; that bump is incidental and behaviour-neutral.

- Phase 5 adds the shared analytics helper (`createTrackEvent`,
  `selectTrackEvent`) to the package. Each app keeps a one-line
  `USE_SHARED_TRACK_EVENT` switch and its original body as
  `trackEvent.legacy.ts`; no legacy code is deleted in Phase 5.

## References

- Roadmap §4.8/§4.9, Phase 4 plan §5/§15.3/§17 P0/P2
- SOLID scan F1 (dead `authToken`) and F2 (10 clients)
- [0026 — Event store ownership](./0026-event-store-ownership.md) (previous ADR)
