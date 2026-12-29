# Architecture Decision Records

One row per ADR. Numbers `0002–0023` are a historical gap: they were never
allocated in this repository, so the sequence intentionally jumps from `0001`
to `0024`. Gaps do not imply missing decisions.

| ADR | Title | Status |
|---|---|---|
| [0001](0001-migrate-to-uv-package-manager.md) | Migrate to uv Package Manager | Accepted (implemented 2025-12-02) |
| [0024](0024-status-field-divergence-analysis.md) | Status Field Divergence Analysis | Accepted (analysis; follow-up implemented as 0025) |
| [0025](0025-extract-designer-data-model.md) | Extract `designer_data` to a Dedicated Model | Accepted |
| [0026](0026-event-store-ownership.md) | Event Store Ownership | Accepted |
| [0027](0027-frontend-client-packaging.md) | Frontend Client Packaging | Accepted |
| [0028](0028-beh-001-005-fixes-design.md) | BEH-001 to BEH-005 Fixes — Design Spec | Accepted (design spec, implemented) |
| [0029](0029-dual-progression-logic.md) | Dual-Logic Tournament Progression | Accepted (historical design) |
| [0030](0030-shared-api-contract-and-event-vocabulary.md) | Shared API Contract and Event Vocabulary | Accepted |
| [0031](0031-rbac-grant-model.md) | RBAC Grant Model: Presets, Single Actions and Derived Roles | Accepted (stub, completed in R1-2/R1-3) |
| [0032](0032-i18n-strategy.md) | Internationalization Strategy | Accepted |
| [0033](0033-i18n-catalog-keys.md) | Internationalization Catalog Keys | Accepted |
| [0034](0034-navigation-catalogue-and-omnisearch.md) | Navigation Catalogue and Omnisearch | Accepted |
| [0035](0035-notifications-in-app-and-email.md) | Notifications: in-app inbox and email as a second channel | Accepted |

The index is checked by `scripts/check_adr_index.py` (always-on in the
`scope_coverage` job): every `adr/*.md` must have an allowed Status and be
linked here, and every link here must resolve.
