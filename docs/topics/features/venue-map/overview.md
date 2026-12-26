# Public venue map (#3245)

The public venue map at `/venues/map/` plots every club venue on OpenStreetMap
(Leaflet) and lets fans filter by league, season, association and category. It
replaces the hand-maintained Google My Maps sheet with data maintained in
LeagueSphere.

## Design decision: one structured venue per club

A `Club` already carries its **venue address** (`venue_name`, `venue_street`,
`venue_postal_code`, `venue_city`, `venue_country`), separate from the legal
club address (`street`, `postal_code`, `city`, `country`). The venue is the
place a club plays its home games, not its legal seat. The map therefore uses
one marker per club (one venue per club) and stores the coordinates on the
`Club` row:

- `venue_latitude`, `venue_longitude` (nullable decimal degrees),
- `venue_coordinate_override` (manual override: never geocode/overwrite),
- `venue_geocoded_address` (internal snapshot of the address last geocoded, so
  unrelated saves do not call Nominatim again and a failed lookup is not
  retried on every save).

`Gameday` gets an optional `venue` FK to `Club` (`related_name="hosted_gamedays"`)
so hosted-gameday matching can be structured instead of text-only. The FK is
optional and backward compatible:

- a gameday with `venue` set is hosted at that club's venue;
- a gameday without `venue` still matches by the legacy free-text rule
  (`Gameday.address` contains the club's venue name or street);
- when a gameday is saved with a `venue` and an empty `address`, the address is
  inherited from the venue; an explicit address is never overwritten.

This answers the open question in #3245: gamedays point at a **venue** (the
club's playing location), not at a home team. A gameday is a venue event; the
teams playing in its games are already linked through `Gameinfo`/`Gameresult`.
There is no separate home-team FK.

The additive migration also backfills `Gameday.venue` from the legacy free-text
address only when exactly one club's venue name or street matches; ambiguous or
unmatched addresses stay unlinked (the text fallback keeps working). No bulk
geocoding runs in the migration.

## Geocoding

`Club.save()` geocodes the venue address through Nominatim (OpenStreetMap) when
the venue address changed or has never been geocoded, unless
`venue_coordinate_override` is set or coordinates were supplied manually. The
service:

- sends an identifying `User-Agent` (`VENUE_GEOCODING_USER_AGENT`),
- enforces at most one request per second across workers with a cache lock
  (`VENUE_GEOCODING_MIN_INTERVAL_SECONDS`, default 1 s),
- never geocodes in bulk (one save = one lookup, skipped when the stored
  geocoded address already matches),
- catches network/parse failures, leaves the coordinates blank and records the
  attempted address; the club then appears in the map's coverage list.

`VENUE_GEOCODING_ENABLED` (env, default true) gates the lookup; the pytest
suite disables it globally so tests never touch the network, and geocoding
tests enable it with mocked HTTP. The club edit page renders a Leaflet map for
the venue: a draggable marker (or map click) sets `venue_latitude` /
`venue_longitude` and enables `venue_coordinate_override`; when no coordinates
are stored yet, the page asks the authenticated `club-venue-geocode` endpoint
to locate the venue address server-side through the same Nominatim service
(`GET /club/<slug>/venue-geocode/`, `club.manage`). **Update map** re-runs that lookup after an address change.

## Public page and endpoint

- `GET /venues/map/` — anonymous server-rendered Django page (Leaflet from
  CDN, OpenStreetMap tiles and attribution). Markers are rendered
  individually in a plain `L.layerGroup` (no clustering), so the whole picture
  stays visible without zooming in. Filters are server-rendered options; markers
  and coverage load from the JSON endpoint on page load and refresh whenever a
  filter changes.
- `GET /api/venues/map/` — read-only, query-flat JSON with `markers` and
  `coverage`. Query parameters: `league` (id or slug), `season` (id or slug),
  `association` (id or abbr) and `category` (`adults`, `women`, `youth`).
  An unknown league/season/association yields an empty 200; an invalid category
  is a 400. ETag/304 uses `build_etag` over the canonical query and the payload,
  so any change to clubs, coordinates, teams, memberships, leagues, seasons,
  associations or upcoming gamedays invalidates the cache.

A club's teams include its own teams and Spielgemeinschaften it co-owns
(`Team.sg_clubs`), matching the club page. Filtering by league/season uses
`SeasonLeagueTeam`; category uses the same `category_bucket` grouping as the
club page (all U-classes = youth). Draft gamedays are never returned. Only
public/aggregate data is exposed (club/venue/team names, categories, the
club's leagues and the next gameday); no player names or pass numbers. Each
marker carries its `leagues` (ordered newest season first), which the page uses
for colouring markers by league or association: two colour-mode buttons
(**Liga**/**Landesverband**, at most one active, default **Landesverband**)
switch the marker colours and legend; selecting a league filter activates
association colouring, selecting an association filter activates league
colouring, and selecting both deactivates colouring. Colours come from a fixed
distinguishable palette assigned per visible category, so legend entries stay
visibly different instead of colliding on similar hues. The `dummy` placeholder
club, teams with location `dummy` and teams whose club is `dummy` are excluded
from the map and its coverage list.

Clubs without coordinates are listed in `coverage` with reason
`missing_venue` (no venue address at all) or `missing_coordinates` (address
present, coordinates blank — including geocoding failures), so the data can be
completed incrementally. On the page, the coverage section is only rendered
for admins (staff / system admin) and league admins; for everyone else it is
not rendered. Its club links open the club edit form (`/club/<slug>/edit/`)
directly; the map intro links to OpenStreetMap in a new tab.

## Rollout / operations

- Migration `0065_venue_map` adds the fields/FK and performs the safe backfill.
- Existing venue text fields and all existing pages keep working; hosted
  gamedays use the structured FK with the text fallback.
- Geocoding is on by default in dev/prod; set `VENUE_GEOCODING_ENABLED=false`
  to disable it in an environment. Existing clubs are geocoded on their next
  save; the coverage list shows what is still missing.
- No new React app, no new model, no tenancy matrix row, no event vocabulary
  change. OpenAPI and `packages/ls-client` types are regenerated from the API
  serializers.
