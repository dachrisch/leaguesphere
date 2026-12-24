# Venue map

At `/venues/map/` you can see all club venues on an OpenStreetMap map. No login is required.

## What you see

- one marker per club with a venue and coordinates,
- in the popup: the club name linking to the [club page](/help/clubs/), the address, the teams playing there and the next gameday,
- for admins and league admins also the **Missing venues and coordinates** list for clubs that cannot be shown on the map yet; clicking a club opens **Edit club** directly.

## Filtering

Pick **League**, **Season**, **Association** or **Category** (adults, women, youth) above the map. Markers and the list update immediately. League and season come from the season's team assignments; category comes from the team category.

The two buttons **League** and **Association** colour the markers by league or by association (only one can be active, or neither). **Association** is active by default. Selecting a league filter automatically activates **Association** colouring; selecting an association filter automatically activates **League** colouring; selecting both filters leaves neither colour button active. A legend below the buttons shows the colours currently in use.

## Maintaining the data

Club managers, league admins and staff maintain the venue on the club page under **Edit club**. There a map shows the venue: the marker is positioned from the venue address and can be dragged (or placed by clicking) to the exact position; the coordinates are taken from the marker. **Update map** (or a changed address) moves the marker to the new address. If the lookup fails, place the marker manually and enable **Manual coordinates**. Draft gamedays are never shown.
