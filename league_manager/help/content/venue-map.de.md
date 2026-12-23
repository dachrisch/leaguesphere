# Spielort-Karte

Unter `/venues/map/` findest du alle Spielorte der Vereine auf einer OpenStreetMap-Karte. Die Karte braucht keine Anmeldung.

## Was du siehst

- einen Marker pro Verein mit Spielort und Koordinaten,
- im Popup: Vereinsname mit Link zur [Vereinsseite](/help/clubs/), Adresse, die dort spielenden Teams und den nächsten Spieltag,
- eine Liste **Fehlende Spielorte und Koordinaten** für Vereine, die noch nicht auf der Karte erscheinen können.

## Filtern

Wähle oben **Liga**, **Saison**, **Verband** oder **Kategorie** (Herren, Damen, Jugend). Die Marker und die Liste aktualisieren sich sofort. Liga und Saison kommen aus den Team-Zuordnungen der Saison, die Kategorie aus der Team-Kategorie.

## Daten pflegen

Vereinsmanager, Liga-Admins und Staff pflegen den Spielort auf der Vereinsseite unter **Verein bearbeiten**. Die Koordinaten werden beim Speichern automatisch über OpenStreetMap (Nominatim) ermittelt. Schlägt das fehl, können Breiten- und Längengrad dort manuell eingetragen und **Koordinaten manuell** aktiviert werden. Entwürfe von Spieltagen werden nie angezeigt.
