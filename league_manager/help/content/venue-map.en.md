# Venue map

At `/venues/map/` you can see all club venues on an OpenStreetMap map. No login is required.

## What you see

- one marker per club with a venue and coordinates,
- in the popup: the club name linking to the [club page](/help/clubs/), the address, the teams playing there and the next gameday,
- a **Missing venues and coordinates** list for clubs that cannot be shown on the map yet.

## Filtering

Pick **League**, **Season**, **Association** or **Category** (men, women, youth) above the map. Markers and the list update immediately. League and season come from the season's team assignments; category comes from the team category.

## Maintaining the data

Club managers, league admins and staff maintain the venue on the club page under **Edit club**. Coordinates are looked up automatically via OpenStreetMap (Nominatim) when saving. If that fails, latitude and longitude can be entered manually and **Manual coordinates** enabled. Draft gamedays are never shown.
