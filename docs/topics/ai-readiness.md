# AI Agent Readiness (Agentic SEO)

LeagueSphere exposes static and dynamic signals so AI agents (ChatGPT, Perplexity, Claude, ...) can discover, understand and correctly cite the platform.

## Static agent files

| Path | Purpose |
|---|---|
| `/robots.txt` | Crawler policy: AI **retrieval** bots allowed (OAI-SearchBot, ChatGPT-User, Claude-SearchBot/User, PerplexityBot/User, Amazonbot, anthropic-ai), **training-only** bots blocked (GPTBot, ClaudeBot, CCBot, Google-Extended, Bytespider, DotBot) |
| `/llms.txt` | Curated site overview following the [llmstxt.org](https://llmstxt.org) spec |
| `/llms-full.txt` | Extended page + API descriptions |
| `/llms-dynamic.txt` | Dynamic data guide: endpoints, freshness, status vocabulary, citation policy |
| `/openapi.json` | OpenAPI schema of the public API (`/api/snapshot/` only) |
| `/data-license.txt` | Licence of the public data (CC BY-NC 4.0) and its exceptions |
| `/facts.json` | Machine-readable brand facts + endpoint catalog with update frequencies |
| `/agents.md` | Welcome file and navigation guide for AI agents (`/agents/` redirects here) |
| `/.well-known/security.txt` | RFC 9116 security contact |

## Dynamic context

Most valuable data (live scores, standings) changes during gamedays and cannot be crawled effectively. Strategy:

1. **One public read-only JSON API**: agents query `/api/snapshot/` instead of scraping HTML. It covers gamedays, games, event logs, teams, standings and live scores; see the [contract](features/public-api/snapshot-v1.md). Every other `/api/` path is internal and must not be advertised in the agent files.
2. **Freshness signals**: the snapshot's `ETag` + `If-None-Match` let agents revalidate cheaply
3. **Snapshot policy** — a game is final when its status is `beendet`; finalized gameday data is stable and safe to cite (documented in `/llms-dynamic.txt`)
4. **Throttling** — anonymous API traffic is rate limited (`AnonRateThrottle`, 120/min), snapshot rebuilds additionally (`snapshot`, `snapshot_rebuild`), in `league_manager/settings/base.py`

## Structured data

- `SportsEvent` JSON-LD on game detail pages (teams, scores, `eventStatus`, `speakable`) — `gamedays/views.py:GamedayGameDetailView._build_sports_event_ld`
- `SportsOrganization` + `SportsTeam` JSON-LD on league table pages — `league_table/views.py:LeagueTableView._build_league_ld`

## Availability during incidents

All agent files and endpoints stay reachable during maintenance mode and database outages: `MaintenanceModeMiddleware._is_exempt` and `DatabaseGuardMiddleware` skip every path in `STATIC_INFO_PATHS` (`league_manager/constants.py`) and `/.well-known/`.

## Testing

- `league_manager/tests/test_ai_readiness.py` — tier 1 files & middleware exemptions
- `league_manager/tests/test_ai_readiness_dynamic.py` — dynamic files, JSON-LD, throttling
- `league_manager/tests/test_public_openapi.py` — `/openapi.json`
- `gamedays/api/tests/test_snapshot_schema.py` — the schema matches real payloads
