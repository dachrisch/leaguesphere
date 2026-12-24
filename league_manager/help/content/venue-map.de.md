# Spielort-Karte

Unter `/venues/map/` findest du alle Spielorte der Vereine auf einer OpenStreetMap-Karte. Die Karte braucht keine Anmeldung.

## Was du siehst

- einen Marker pro Verein mit Spielort und Koordinaten,
- im Popup: Vereinsname mit Link zur [Vereinsseite](/help/clubs/), Adresse, die dort spielenden Teams und den nächsten Spieltag,
- für Admins und Liga-Admins zusätzlich die Liste **Fehlende Spielorte und Koordinaten** für Vereine, die noch nicht auf der Karte erscheinen können. Ein Klick auf einen Verein öffnet direkt **Verein bearbeiten**.

## Filtern

Wähle oben **Liga**, **Saison**, **Verband** oder **Kategorie** (Erwachsene, Damen, Jugend). Die Marker und die Liste aktualisieren sich sofort. Liga und Saison kommen aus den Team-Zuordnungen der Saison, die Kategorie aus der Team-Kategorie.

Die beiden Schaltflächen **Liga** und **Landesverband** färben die Marker nach Liga bzw. Verband ein (höchstens eine ist aktiv, beide können aus sein). Standardmäßig ist **Landesverband** aktiv. Eine Auswahl im Liga-Filter aktiviert automatisch die Färbung nach **Landesverband**, eine Auswahl im Verbands-Filter automatisch nach **Liga**; sind beide Filter gewählt, ist keine Färbung aktiv. Eine Legende unter den Schaltflächen zeigt die verwendeten Farben.

## Daten pflegen

Vereinsmanager, Liga-Admins und Staff pflegen den Spielort auf der Vereinsseite unter **Verein bearbeiten**. Dort zeigt eine Karte den Spielort: Der Marker wird aus der Spielort-Adresse ermittelt und kann auf die genaue Position gezogen (oder per Klick gesetzt) werden; die Koordinaten werden aus dem Marker übernommen. **Karte aktualisieren** (oder eine geänderte Adresse) verschiebt den Marker auf die neue Adresse. Schlägt die automatische Suche fehl, kann der Marker manuell gesetzt und **Koordinaten manuell** aktiviert werden. Entwürfe von Spieltagen werden nie angezeigt.
