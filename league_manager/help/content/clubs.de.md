# Vereine

Jeder Verein hat eine öffentliche Seite unter `/club/<slug>/`: Profil, Spielort, Kennzahlen und alle Teams auf einen Blick. Du erreichst sie über den Vereinsnamen auf der Teamseite.

Die Seite zeigt:

- das Vereinsprofil mit Logo, Name, Homepage und Verband,
- die Vereinsadresse und den **Spielort**, an dem gespielt wird,
- **Kennzahlen**: Schiedsrichter des Vereins, ausgerichtete Spieltage am Spielort und gespielte Spiele,
- **Teams, Spieler und Sideline-Personal nach Kategorie** (Herren, Damen, Jugend),
- **Schiedsrichter des Vereins**, gruppiert nach ihrem zugeordneten Team,
- alle Teams des Vereins: ein Klick führt in den [Roster](/help/roster/) der laufenden Saison.

Für Gäste sind Namen und Passnummern im Roster unkenntlich - genau wie überall auf der Plattform. Auch die Namen der Schiedsrichter sind auf der Vereinsseite für Gäste maskiert; wer `officials.read_unmasked` für ein Team oder den Verein hat (Staff, Liga-Admin, Teammanager für das eigene Team, Vereinsmanager für den eigenen Verein), sieht sie unverkürzt.

## Schiedsrichter verwalten

Berechtigte (Vereinsmanager des eigenen Vereins, Liga-Administratoren der Liga eines Teams und Staff) können auf der Vereinsseite jeden Schiedsrichter des Vereins einem anderen Team **desselben Vereins** zuordnen. Ein direktes POST mit einer fremden Schiedsrichter- oder Team-ID wird serverseitig abgewiesen; bis eigenständige Spielgemeinschaften modelliert sind, sind nur die eigenen Teams des Vereins Ziel. Jede erfolgreiche Umsetzung erzeugt genau einen Eintrag im Änderungsverlauf (`referee_reassigned` mit Schiedsrichter und altem → neuem Team); eine Zuordnung zum bisherigen Team ist ein No-op ohne Verlaufseintrag.

Moodle-Abgleich: Ist der Schiedsrichter mit Moodle verknüpft (`external_id`), schreibt LeagueSphere bei aktiviertem `MOODLE_TEAM_WRITEBACK_ENABLED` die Profilfelder `teamname` (vollständige Teambeschreibung) und `teamid` zurück. Das gilt auch für einen Moodle-Report-Lauf: Weicht das Moodle-Profil von der lokalen Zuordnung ab, korrigiert der Sync Moodle für bestehende Schiedsrichter. LeagueSphere bleibt maßgeblich: Ein späterer Moodle-Abgleich überschreibt die lokale Teamzuordnung nie, sondern korrigiert Moodle erneut. Ist der Abgleich aus, bleibt die abweichende lokale Zuordnung bestehen und erscheint als `team_writeback_issues` im Report; neu angelegte Schiedsrichter ohne lokale Zuordnung übernehmen weiterhin das passende Moodle-Team. Schiedsrichter ohne Moodle-Verknüpfung werden nur lokal geändert und in der Oberfläche markiert; ein fehlgeschlagener Moodle-Schreibvorgang lässt die lokale Änderung bestehen und wird als Warnung gemeldet. Der Abgleich ist standardmäßig deaktiviert.

## Verein bearbeiten

Berechtigte sehen auf der Vereinsseite den Link **Verein bearbeiten** (`/club/<slug>/edit/`): dort werden Name, Homepage, Vereinsadresse, Spielort, Verband und Logo gepflegt. Die Homepage muss eine `http`- oder `https`-Adresse sein; andere Schemes werden abgelehnt. Jede erfolgreiche Änderung steht danach im Verlauf.

Bearbeiten dürfen der **Vereinsmanager** des eigenen Vereins, Liga-Administratoren der Liga, in der ein Team des Vereins spielt, und Staff. Gäste, normale Konten und Manager anderer Vereine sehen den Link nicht und werden beim direkten Aufruf abgewiesen.

## Änderungsverlauf

Staff, Liga-Administratoren und der Vereinsmanager des Vereins sehen auf der Vereinsseite den Link zum **Verlauf** `/club/<slug>/history/`: Datum, Person, Aktion, alte → neue Werte und Notiz der Änderungen am Verein. Der Verlauf ist nur für diese Konten sichtbar; Gäste, normale Konten und Manager anderer Vereine sehen ihn nicht. Die Rolle **Vereinsmanager** gilt nur für den eigenen Verein (Profil, Verlauf und Rollen des Vereins).
