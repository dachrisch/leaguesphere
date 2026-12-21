# Vereine

Jeder Verein hat eine öffentliche Seite unter `/club/<slug>/`: Profil, Spielort, Kennzahlen und alle Teams auf einen Blick. Du erreichst sie über den Vereinsnamen auf der Teamseite.

Die Seite zeigt:

- das Vereinsprofil mit Logo, Name, Homepage und Verband,
- die Vereinsadresse und den **Spielort**, an dem gespielt wird,
- **Kennzahlen**: Schiedsrichter des Vereins, ausgerichtete Spieltage am Spielort und gespielte Spiele,
- **Teams, Spieler und Sideline-Personal nach Kategorie** (Herren, Damen, Jugend),
- alle Teams des Vereins: ein Klick führt in den [Roster](/help/roster/) der laufenden Saison.

Für Gäste sind Namen und Passnummern im Roster unkenntlich - genau wie überall auf der Plattform.

## Verein bearbeiten

Berechtigte sehen auf der Vereinsseite den Link **Verein bearbeiten** (`/club/<slug>/edit/`): dort werden Name, Homepage, Vereinsadresse, Spielort, Verband und Logo gepflegt. Die Homepage muss eine `http`- oder `https`-Adresse sein; andere Schemes werden abgelehnt. Jede erfolgreiche Änderung steht danach im Verlauf.

Bearbeiten dürfen der **Vereinsmanager** des eigenen Vereins, Liga-Administratoren der Liga, in der ein Team des Vereins spielt, und Staff. Gäste, normale Konten und Manager anderer Vereine sehen den Link nicht und werden beim direkten Aufruf abgewiesen.

## Änderungsverlauf

Staff, Liga-Administratoren und der Vereinsmanager des Vereins sehen auf der Vereinsseite den Link zum **Verlauf** `/club/<slug>/history/`: Datum, Person, Aktion, alte → neue Werte und Notiz der Änderungen am Verein. Der Verlauf ist nur für diese Konten sichtbar; Gäste, normale Konten und Manager anderer Vereine sehen ihn nicht. Die Rolle **Vereinsmanager** gilt nur für den eigenen Verein (Profil, Verlauf und Rollen des Vereins).
