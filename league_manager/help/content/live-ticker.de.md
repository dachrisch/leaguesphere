# Liveticker

Der Liveticker zeigt die Spiele eines Spieltags mit Live-Ergebnis und
Spielverlauf. Ein Konto brauchst du dafür nicht.

## Öffnen

1. Oben in der Kopfzeile den Ticker-Link antippen. Er heißt **LIVE**, solange
   ein Spiel läuft, **heute**, wenn heute noch Spiele folgen, sonst
   **Liveticker**.
2. Oben stehen Liga und Spieltag; beim Öffnen ist der heutige Spieltag gewählt.
3. Ein Spiel unter **Ergebnisse** antippen, um seinen Verlauf zu sehen.
   **Alle Ereignisse** klappt die vollständige Liste auf.

Der zweite Weg führt über die [Spieltage](/help/gamedays/): Die Zeile des
heutigen Spieltags trägt einen Chip wie **LIVE** oder **heute 13:30**, der
selbst zum Ticker führt.

Der dritte Weg ist das Menü **Team** → **📡 Liveticker v2**.

## Live-Anzeige

Über der Anzeige steht, wie aktuell sie ist:

- **Live** – neue Ergebnisse und Ereignisse kommen sofort an.
- **Verbindung wird wiederhergestellt …** – die Live-Verbindung ist
  abgebrochen und wird neu aufgebaut.
- **Aktualisierung alle 60 s** – die Live-Verbindung steht nicht; die Seite
  fragt das Ergebnis jede Minute ab.

Neu eingetroffene Ereignisse werden kurz hervorgehoben.

## Spielernamen (DSGVO)

Zu einem Ereignis zeigt der Ticker normalerweise nur die Trikotnummer. Die
Liga-Organisation kann in der **Liga-Verwaltung** (`/league-admin/`) unter
**Liga-Saison-Konfigurationen** je Liga und Saison das Häkchen
**Show player names in liveticker** setzen. Es ist standardmäßig aus: Solange
es aus ist, verlässt kein Spielername den Server. Ist es an, steht neben der
Nummer der Nachname des Spielers – nur für Spieler, die auf dem
Spielberichtsbogen dieses Spieltags stehen.

## Teilen

Das Teilen-Symbol öffnet ein kleines Menü. Dort kannst du einen Link zum
Spiel teilen, die Ergebnis-Karte als Bild teilen oder die Karte in einem
neuen Tab öffnen. Der Link führt direkt zum aufgeklappten Spiel:
`/liveticker/v2/gameday/<Spieltag>/game/<Spiel>/`; die Startseite des
Livetickers bleibt `/liveticker/v2/`.

Ist kein Spiel aufgeklappt, teilt das Teilen-Symbol oben im Kopf den Link
zum nächsten Spiel, wenn eins feststeht. Den Kalender erreichst du über das
Kalender-Symbol im Kopf.

## Mehr vom Ticker

Teams folgen, Push-Nachrichten und Kalender-Abos erklärt
[Benachrichtigungen & Kalender](/help/fan-notifications/).

## Häufige Fragen

**Warum sehe ich kein Spiel?**
Es läuft gerade keins und es ist keins geplant – dann zeigt der Ticker das
nächste Spiel mit Uhrzeit oder Countdown.

**Muss ich die Seite neu laden?**
Nein. Ergebnisse und Verlauf aktualisieren sich selbst. Nur bei
**Aktualisierung alle 60 s** dauert es bis zu einer Minute.
