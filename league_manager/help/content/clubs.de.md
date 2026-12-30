# Vereine

Jeder Verein hat eine öffentliche Seite unter `/club/<slug>/`: Profil, Spielort, Kennzahlen und alle Teams auf einen Blick. Du erreichst sie über den Vereinsnamen auf der Teamseite oder über die durchsuchbare [Liste aller Vereine](/club/) (Menü **Team** → **Übersicht**, ohne Anmeldung). Alle Spielorte findest du außerdem auf der [Spielort-Karte](/help/venue-map/).

Die Seite zeigt:

- das Vereinsprofil mit Logo, Name, Homepage, E-Mail, Facebook, Instagram, YouTube und Verband,
- die **Vereins-Navigation** oben mit dem Verein, seinen Teams, den Offiziellen-Seiten der Teams und dem Einstieg in die Spieltage,
- die Vereinsadresse und den **Spielort**, an dem gespielt wird, jeweils einzeilig und als Link auf OpenStreetMap; darunter eine OpenStreetMap-Karte des Spielorts, sobald Koordinaten hinterlegt sind,
- **Kennzahlen**: Offizielle des Vereins mit gültiger Lizenz, **Spielende** (Spieler:innen), ausgerichtete Spieltage am Spielort und gespielte Spiele; die Karten **Spieltage am Spielort** und **Spiele diese Saison** öffnen die Listen der Saison,
- **Teams, Spieler und Sideline-Personal nach Kategorie** (Erwachsene, Damen, Jugend),
- **Teams** mit Kategorie- und Liga-Abzeichen; ohne gepflegten Anzeigenamen wird die Team-Beschreibung angezeigt, die Liga-Abzeichen führen zur Tabelle der laufenden Saison,
- **Liveticker-Karten** mit den Ergebnissen laufender Spiele des Vereins, solange ein Spiel live ist,
- **Offizielle des Vereins** am Seitenende, gruppiert nach ihrem zugeordneten Team mit Lizenz-Abzeichen und Team-Statistik; der Teamname führt zur Offiziellen-Seite des Teams,
- alle Teams des Vereins: ein Klick führt in den [Roster](/help/roster/) der laufenden Saison; Berechtigte können ein Team direkt über das Symbol **Team umbenennen oder verschieben** in den Vereinswechsel-Workflow führen.

Die vollständige Offiziellen-Liste sehen nur angemeldete Staff-, Liga-, Vereins- und Teamverantwortliche (die Schnittstelle `officials.read_unmasked` für ein Team des Vereins); Gäste und andere Konten sehen nur die Offiziellen-Kennzahl, nicht die Liste. Berechtigte sehen bei jedem Offiziellen die aktuelle Lizenz als blaues Abzeichen mit Gültigkeitsdatum (rot bei abgelaufener Lizenz), den Namen verlinkt auf die Einsatzliste der Saison und pro Team eine Karten-Übersicht der Lizenzverteilung. Die Lizenzkarten filtern nur die Liste des jeweiligen Teams (F1 bis F4 und **Keine Lizenz**; abgelaufene Lizenzen bleiben bei ihrer Lizenz sichtbar, zählen aber nicht in den Lizenzstatistiken); ein erneuter Klick auf dieselbe Karte oder auf **Offizielle** hebt den Filter auf.

## Spielgemeinschaften (SG)

Eine Spielgemeinschaft ist ein **eigenes Team**, das von 2 bis 5 Vereinen gemeinsam gestellt wird. Die Mitgliedsvereine bleiben getrennte Vereine: Spieler gehören weiter ihrem Heimatverein und werden für die SG lediglich ausgeliehen (Leihe statt Transfer, ohne Wechselsperre). Ein Wechsel zwischen zwei Mitgliedsvereinen derselben SG sowie der Wechsel von der SG zu einem anderen Mitgliedsverein als dem Heimatverein des Spielers ist weiterhin ein echter Transfer mit Sperre.

Die SG erscheint auf der Vereinsseite jedes Mitgliedsvereins mit der Kennzeichnung **SG** und der Liste ihrer Mitgliedsvereine; der Roster-Link führt wie bei einem eigenen Team zum Kader der SG. Die SG hat einen eigenen Namen und ein optionales eigenes Logo, das nie auf das Logo eines einzelnen Mitgliedsvereins zurückfällt.

Die Mitgliedsvereine und ihre Teams werden in der Liga-Verwaltung gepflegt. Für die Leihe wird pro Liga eine Team-Beziehung der SG zu den Teams der Mitgliedsvereine hinterlegt; die als Unterteam markierten Partner erhalten auf dem Spielberichtsbogen die Kennzeichnung **2**. Der Vereinsmanager jedes Mitgliedsvereins kann Teammanager für die SG bestellen und die Schiedsrichter der SG verwalten.

## Schiedsrichter verwalten

Berechtigte (Vereinsmanager des eigenen Vereins, Liga-Administratoren der Liga eines Teams und Staff) können auf der Vereinsseite jeden Schiedsrichter des Vereins einem anderen Team **desselben Vereins oder einer Spielgemeinschaft mit Beteiligung des Vereins** zuordnen; der Button heißt **Zuweisen**. Ein direktes POST mit einer fremden Schiedsrichter- oder Team-ID wird serverseitig abgewiesen. Jede erfolgreiche Zuordnung erzeugt genau einen Eintrag im Änderungsverlauf (`referee_reassigned` mit Schiedsrichter und altem → neuem Team) und meldet in der Oberfläche den Namen des Schiedsrichters und das neue Team; eine Zuordnung zum bisherigen Team ist ein No-op ohne Verlaufseintrag.

Moodle-Abgleich: Ist der Schiedsrichter mit Moodle verknüpft (`external_id`), schreibt LeagueSphere bei aktiviertem `MOODLE_TEAM_WRITEBACK_ENABLED` die Profilfelder `teamname` (vollständige Teambeschreibung) und `teamid` zurück. Das gilt auch für einen Moodle-Report-Lauf: Weicht das Moodle-Profil von der lokalen Zuordnung ab, korrigiert der Sync Moodle für bestehende Schiedsrichter. LeagueSphere bleibt maßgeblich: Ein späterer Moodle-Abgleich überschreibt die lokale Teamzuordnung nie, sondern korrigiert Moodle erneut. Ist der Abgleich aus, bleibt die abweichende lokale Zuordnung bestehen und erscheint als `team_writeback_issues` im Report; neu angelegte Schiedsrichter ohne lokale Zuordnung übernehmen weiterhin das passende Moodle-Team. Schiedsrichter ohne Moodle-Verknüpfung werden nur lokal geändert und in der Oberfläche markiert; ein fehlgeschlagener Moodle-Schreibvorgang lässt die lokale Änderung bestehen und wird als Warnung gemeldet. Der Abgleich ist standardmäßig deaktiviert.

## Verein bearbeiten

Berechtigte sehen auf der Vereinsseite den Button **Verein bearbeiten** (`/club/<slug>/edit/`): dort werden Name, **Anzeigename**, Homepage, E-Mail, Facebook, Instagram, YouTube, Vereinsadresse, Spielort, Verband und Logo sowie die **Anzeigenamen der eigenen Teams** gepflegt. Eine Karte zeigt den Spielort; der Marker wird aus der Spielort-Adresse ermittelt und kann auf die genaue Position gezogen oder per Klick gesetzt werden. Die Koordinaten werden aus dem Marker übernommen. Homepage und Social-Media-Links müssen `http`- oder `https`-Adressen sein; andere Schemes werden abgelehnt. Jede erfolgreiche Änderung steht danach im Verlauf.

Bearbeiten dürfen der **Vereinsmanager** des eigenen Vereins, Liga-Administratoren der Liga, in der ein Team des Vereins spielt, und Staff. Gäste, normale Konten und Manager anderer Vereine sehen den Link nicht und werden beim direkten Aufruf abgewiesen. Der Vereinsmanager kann auch die Anzeigenamen der Spielgemeinschaften pflegen, an denen sein Verein beteiligt ist; jede Änderung wird im Verlauf aller Mitgliedsvereine protokolliert.

## Team bearbeiten

Berechtigte bearbeiten ein Team direkt unter `/club/<slug>/team/<pk>/edit/`: änderbar sind **Logo**, **Anzeigename**, **Verband**, **Verein** und **Kategorie**; Name, Teamname und Ort werden nur angezeigt. Die Rolle dafür ist `roster.edit` auf dem Team (Teammanager, Vereinsmanager, Liga-Admin). Einen Vereinswechsel mit Genehmigung und Namenshistorie findest du im [Teamwechsel-Workflow](/help/team-leave-rename/).

## Deine Teams

Unter **Meine Teams** (`/teammanager/`) findest du alle Teams und Vereine, die du verwaltest oder zu denen du gehörst – als Liga-Admin nach Ligen gruppiert, als Vereins- oder Teammanager nach Vereinen; ein Umschalter wechselt die Gruppierung. Spielgemeinschaften stehen in der Vereinsansicht einmal unter **Spielgemeinschaften**.

## Fan-Anzeigenamen

Fans sehen in Liveticker, Ergebnis-Karte, Kalender und Benachrichtigungen den **Anzeigenamen des Teams** (sonst seine `Team.description`). In Spielplan, Widget und Karte erscheint stattdessen eine **Marke** statt der vollständigen Teambeschreibung. Die Marken-Auflösung ist bewusst einfach und deterministisch:

1. Der **Anzeigename des Teams**, falls gesetzt (z. B. „Lichtenberg Lions“ oder „Lichtenberg Lions II“),
2. sonst der **Anzeigename des Vereins** ohne Rechtssuffix (z. B. „Nürnberg Renegades“ statt „Nürnberg Renegades e.V.“),
3. sonst der **rechtliche Vereinsname**.

Spielgemeinschaften und Teams ohne Verein behalten immer ihren eigenen Namen und fallen nie auf einen Mitgliedsverein zurück. Hat ein Vereinsteam eine Kategorie (Erwachsene, Damen, U13, …), wird sie als Badge angezeigt (z. B. „Augsburg Centurions“ + **U13**). Tragen zwei Teams in derselben Ansicht oder demselben Spiel denselben Namen, wird automatisch eine Kategorie oder ein eindeutiger römischer Zusatz (II, III, …) ergänzt. Marken werden nie aus Freitextnamen geraten, sondern nur über die optionalen Anzeigenamen gepflegt.

Die **Vereinsseite** behält den rechtlichen Vereinsnamen als Überschrift und listet die Teams mit ihrer Fan-Marke sowie die Spielgemeinschafts-Struktur. Die Verwaltungsoberflächen (Passcheck, Roster, Teamverwaltung) zeigen weiterhin die vollständige, eindeutige `Team.description`; sie bleibt auch der Schlüssel für den Moodle-Abgleich.

## Änderungsverlauf

Staff, Liga-Administratoren und der Vereinsmanager des Vereins sehen auf der Vereinsseite den Link zum **Verlauf** `/club/<slug>/history/`: Datum, Person, Aktion, alte → neue Werte und Notiz der Änderungen am Verein. Änderungen an der SG-Mitgliedschaft eines Vereins erscheinen dort als **SG-Mitglied hinzugefügt** bzw. **SG-Mitglied entfernt**. Der Verlauf ist nur für diese Konten sichtbar; Gäste, normale Konten und Manager anderer Vereine sehen ihn nicht. Die Rolle **Vereinsmanager** gilt nur für den eigenen Verein (Profil, Verlauf und Rollen des Vereins).
