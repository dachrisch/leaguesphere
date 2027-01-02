# Features

Feature specifications, requirements, and documentation.

## Quick Links

Current features:
- [What's New 2026](./whats-new-2026.md) — Major user-facing features shipped since late 2025
- [Gameday Designer](./gameday-designer/) — Flowchart-based game schedule design
- [Gameday Live Updates](./liveticker/) — Real-time game progress updates
- [Scorecard v2](./scorecard-v2/overview.md) — `/scorecard/v2/`: the offline-capable field app and default scorecard
- [Legacy scorecard and liveticker sunset](./legacy-app-sunset.md) — v2 is the only app; old v1 addresses redirect to v2
- [League Table](./league-table/) — League standings and team statistics
- [Roster Management](./roster-management/overview.md) - /roster/: per-season player lists, soft delete, audit trail, transfers ([cutover/alpha](./roster-management/cutover.md))
- [Roster management analytics](./roster-management/analytics.md) — Journey Dashboard adoption, workflow and season readiness metrics
- [Season Rollover](./season-rollover/overview.md) — Staff flow from a new season to league/team assignment and the first gameday
- [Personal Home](./personal-home/overview.md) — `/home/`: next gameday, checks, season break, official and staff states
- [Navigation and site header](./navigation/overview.md) — option D header, "Alle Bereiche" catalogue, omnisearch and the React app headers
- [Public venue map](./venue-map/overview.md) — `/venues/map/`: filterable OpenStreetMap of all club venues, with geocoded coordinates and a data-coverage list
- [Share Widget](./share-widget/) — Embeddable scores/fixtures/standings for club sites
- [Public API](./public-api/) — `/api/snapshot/`, the only public, cross-origin readable endpoint
- [Officials Self-Service](./officials-selfservice.md) — officials claim/add their own assignments and manage their external games
- [Flag & Fun registrations](./flagfun-registrations.md) — teams register for Flag & Fun tournaments outside AFVD play; the Landesverband sees its teams' registrations
- [Associations (Verbände)](./associations/overview.md) — profile/hierarchy, league ownership, public dashboard, association officials list, presets/delegation and D38 migration

## Overview

Each feature is documented in its own subdirectory:
- `overview.md` — What the feature does and why
- `specification.md` — Technical design and implementation details
- `requirements.md` — User-facing requirements and behavior

### Adding a New Feature

1. Create `features/[feature-name]/` subdirectory
2. Add `overview.md`, `specification.md`, `requirements.md`
3. Update this README.md to link the new feature
4. Reference the feature doc from the main `/docs/README.md`
