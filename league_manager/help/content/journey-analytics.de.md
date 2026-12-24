# Auswertungen

Der Bereich **Auswertungen** zeigt, wie LeagueSphere systemweit genutzt wird und wie bereit die Ligen für den Spieltag sind. Du erreichst ihn über das Menü **Auswertungen** → **Journey Dashboard**. Er ist nur für Nutzer:innen mit der Berechtigung `analytics.read` sichtbar (derzeit Staff); Teams und Spieler:innen sehen ihn nicht.

## Was du dort findest

1. Oben das Zeitfenster **Letzte 7 Tage**, **Letzte 30 Tage** oder **Letzte 90 Tage** wählen.
2. Unter **Saisonbereitschaft** stehen registrierte Teams, aktive Kaderzeilen, Sideline-Einträge und Spieltagsauswahl der laufenden Saison.
3. Unter **Kaderverwaltung** stehen Kaderänderungen, Transfers, Anträge, Sperren und Sideline-Präsenz – auch aufgeschlüsselt nach Liga.
4. Weitere Bereiche des Dashboards fassen Nutzung und Sitzungen der Bedienbereiche zusammen.

## Spiel-Fortschritt und Vereinskennzahlen

Unter `/gamedays/progress/` zeigt das Dashboard nach der Anmeldung die Spieltage der nächsten 21 Tage (7 Tage zurück, 14 Tage voraus) und lässt sich nach **Liga**, **Saison** und **Verein** filtern. Mit einem gewählten Verein erscheint die **Vereinsübersicht**:

- **21-Tage-Fenster**: anstehende Spieltage am Spielort, laufende Spiele, letzte Ergebnisse und die Schiedsrichter-Abdeckung der Vereins- und SG-Spiele (besetzte Pflichtpositionen, vollständig besetzte Spiele, Lizenzprüfung).
- **Saisonkennzahlen**: Teams, Spieler:innen und Sideline-Personal nach Kategorie, Schiedsrichter sowie Spiele, Siege/Niederlagen/Unentschieden und Punkte über alle Teams des Vereins. Spielgemeinschaften zählen bei allen Mitgliedsvereinen mit.

Ausgewertet werden vorhandene Daten; es gibt nur Zahlen und interne IDs, keine Namen, Notizen oder Passnummern. Was die Zahlen bedeuten, steht unter [Roster](/help/roster/).

## Häufige Fragen

**Warum sehe ich den Menüpunkt nicht?**
Das Dashboard setzt `analytics.read` voraus. Ohne diese Berechtigung gibt es keinen Menüpunkt und die API verweigert den Zugriff.

**Warum sind manche Kacheln noch leer?**
Für ein Zeitfenster zählen nur Ereignisse innerhalb der letzten 90 Tage. Die Saisonbereitschaft bezieht sich auf die Saison des aktuellen Kalenderjahres.

**Warum fehlen im Vereinsfilter Vereine?**
Es werden alle Vereine angeboten; Kennzahlen erscheinen erst nach Auswahl eines Vereins. Vereine ohne Teams oder Saison zeigen leere bzw. nullgesetzte Kennzahlen.
