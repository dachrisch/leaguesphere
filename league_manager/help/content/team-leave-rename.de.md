# Team verlässt Verein und wird umbenannt

Wenn ein Team zu einem anderen Verein wechselt und dabei einen neuen Namen bekommt, bleibt es dasselbe Team: Ergebnisse, Tabellen, Spielberichte und der Kader hängen weiter an derselben Team-ID. Spieler wechseln mit dem Team mit; es entstehen dabei **keine** Spielertransfers oder Wechselsperren.

## Ablauf

1. Ein Vereinsmanager des bisherigen Vereins (bei Spielgemeinschaften eines Mitgliedsvereins) oder ein Liga-Admin öffnet in **Meine Teams** (`/teammanager/`) beim Team **Team verschieben** (auf der Vereinsseite geht es ebenfalls über das Symbol **Team umbenennen oder verschieben**).
2. Neue Identität eintragen: Kurzname, Teamname und optional Anzeigename.
3. Zielverein wählen oder einen neuen Verein mit seinen Daten anlegen; für eine reine Umbenennung bleibt das Feld leer.
4. Grund und wirksames Datum angeben und den Antrag stellen.
5. Ein Liga-Admin genehmigt oder lehnt den Antrag unter **Teamwechsel-Anträge** ab.

Der Antrag wird serverseitig erneut geprüft; fremde IDs und unberechtigte Aufrufe werden abgewiesen.

## Namenshistorie

Die Liga-Tabelle zeigt für jede Saison den Namen, der am Saisonende gültig war. In der laufenden Saison erscheint hinter dem aktuellen Namen ein **ehemals …**-Hinweis; historische Saisons zeigen nur den damaligen Namen. Spielberichte verwenden den Namen am Spieltag. Die Suche in Tabelle, Teamliste und `/api/teams/` findet auch frühere Namen.

## Spielgemeinschaften

Ein SG-Team hat keinen einzelnen Verein. Ein Vereinswechsel ist für SG-Teams deshalb nicht möglich; eine reine Umbenennung wird im Verlauf aller Mitgliedsvereine protokolliert und lässt die Mitgliedschaft unverändert.

## Verlauf und Moodle

Der Wechsel erzeugt im Vereinsverlauf **Team entfernt** (alter Verein), **Team hinzugefügt** (neuer Verein) und **Umbenannt** mit altem und neuem Namen, wirksamem Datum und Grund. Der alte `Team.description` bleibt als Suchalias für den Moodle-Abgleich erhalten. Bei aktiviertem `MOODLE_TEAM_WRITEBACK_ENABLED` wird der neue Teamname an verknüpfte Schiedsrichter geschrieben; nicht verknüpfte Schiedsrichter werden in der Oberfläche markiert.
