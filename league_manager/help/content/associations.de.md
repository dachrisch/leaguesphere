# Verbände

Jeder Verband hat eine öffentliche Seite unter `/association/<slug>/`. Über die
durchsuchbare [Liste aller Verbände](/association/) (Menü **Verbände**, ohne
Anmeldung) erreichst du Profil, zugehörige Ligen, Mitgliedsvereine und
Schiedsrichter. Verbände über dem Dachverband heißen Unterverbände; der
Dachverband zeigt sie als Karten an.

<figure class="help-figure">
  <img src="/static/help/img/verbaende.png" alt="Verbandsseite mit Kennzahlen, Spieltagen, Ligen und Mitgliedsvereinen">
  <figcaption>Die Verbandsseite mit Kennzahlen, Spieltagen, Ligen und Mitgliedsvereinen.</figcaption>
</figure>

## Was du siehst

- das Verbandsprofil mit Logo, Kürzel, Name und Social-Media-Links,
- **Kennzahlen** zu Vereinen, Offiziellen, Spielenden und Spieltagen,
- die kommenden Spieltage (höchstens drei) und den letzten Spieltag mit Ergebnissen,
- die Tabelle nach Altersklasse und die Liste der Unterverbände,
- die eigenen **Ligen** mit Team- und Spieltagzahl und dem nächsten Spieltag,
- die **Mitgliedsvereine** mit ihren Teams sowie Auswahlteams (z. B. „Deutschland U19“),
- die **Lizenzkarten** der Offiziellen und die vollständige [Schiedsrichterliste](/association/<slug>/officials/).

## Offizielle

Die Offiziellenliste führt gemeldete Offizielle des Verbands und die in den
Verbands-Ligen eingesetzten Offiziellen zusammen. Standardmäßig werden nur
gültige Lizenzen angezeigt; der Filter **Alle** oder **Ohne gültige Lizenz**
erweitert bzw. verengt die Liste. Ein Umschalter gruppiert nach **Liga**,
**Verein** oder **Flache Liste**. Teams, Namen, Lizenz, E-Mail und
Lehrgangs-Anmeldung bleiben für Gäste maskiert; nur berechtigte
Verbands-, Länder- und Staff-Konten sehen Namen und Kontaktdaten. Der
CSV-Download steht nur diesen Konten zur Verfügung.

## Verband bearbeiten und Rollen

Berechtigte sehen auf der Verbandsseite die Buttons **Bearbeiten** und
**Verlauf**. Unter **Bearbeiten** werden Name, Kürzel, Slug, Logo und
Social-Media-Links gepflegt; den übergeordneten Verband ändert nur die
Systemverwaltung. Jede erfolgreiche Änderung steht im **Verlauf**.
Rollen vergibst du unter **Rollen verwalten** auf `/access/people/association/<id>/`.

## Häufige Fragen

- **Warum sehe ich keine Schiedsrichter-Namen?** Namen sind nur für Konten mit
  `officials.read_unmasked` oder `officials.manage` des Verbands sichtbar.
- **Was passiert mit dem alten Link `/officials/<Kürzel>/list/`?** Er leitet
  dauerhaft auf die neue Verbandsseite weiter.
