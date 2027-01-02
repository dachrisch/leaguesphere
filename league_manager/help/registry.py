"""Registry of in-app help topics.

Topics are described here (not parsed from filenames) so grouping and order
stay explicit. Content lives next to this module in ``content/`` as
``<slug>.<lang>.md``. Adding a topic means adding an entry here plus a German
Markdown file; an English file can follow later with no code changes.
"""

from dataclasses import dataclass
from typing import Dict, Optional

from core.authz import decide
from gamedays.permissions import user_actor

DEFAULT_LANGUAGE = "de"


@dataclass(frozen=True)
class HelpTopic:
    slug: str
    group: str
    title: Dict[str, str]
    summary: Dict[str, str]
    icon: str
    order: int
    video: Optional[str] = None
    tutorial: Optional[str] = None
    featured: bool = False
    # Staff-only topics are hidden from everyone else: no index card, no
    # sidebar entry, and the topic URL returns 404. Content may contain
    # internal details (hosts, credentials handling) that must not be public.
    staff_only: bool = False
    # The action that shows a staff-only topic (R3-9): decided through the
    # platform `misc` switch; while it is off, `is_staff` decides as before.
    action: Optional[str] = None


HELP_GROUPS: Dict[str, Dict[str, object]] = {
    "neu": {
        "title": {"de": "Neu in 2026", "en": "New in 2026"},
        "order": 5,
    },
    "getting-started": {
        "title": {"de": "Erste Schritte", "en": "Getting started"},
        "order": 10,
    },
    "spielbetrieb": {
        "title": {"de": "Spielbetrieb", "en": "Running your league"},
        "order": 20,
    },
    "funktionen": {
        "title": {"de": "Funktionen", "en": "Features"},
        "order": 30,
    },
    "staff": {
        "title": {"de": "Nur für Staff", "en": "Staff only"},
        "order": 40,
    },
}


HELP_TOPICS = [
    HelpTopic(
        slug="whats-new-2026",
        group="neu",
        title={"de": "Was ist neu 2026", "en": "What's New 2026"},
        summary={
            "de": "Die wichtigsten neuen Funktionen seit Ende 2025 im Überblick.",
            "en": "A roundup of the major new features since late 2025.",
        },
        icon="bi-stars",
        order=10,
        featured=True,
    ),
    HelpTopic(
        slug="home",
        group="getting-started",
        title={"de": "Startseite", "en": "Home"},
        summary={
            "de": "Deine Seite nach der Anmeldung: nächster Spieltag, offene Aufgaben und Wege in den Rest der Plattform.",
            "en": "Your page after signing in: next gameday, open tasks and ways into the rest of the platform.",
        },
        icon="bi-house-door",
        order=5,
    ),
    HelpTopic(
        slug="getting-started",
        group="getting-started",
        title={"de": "Erste Schritte", "en": "Getting started"},
        summary={
            "de": "Was LeagueSphere ist, welche Rollen es gibt und wie du dich anmeldest.",
            "en": "What LeagueSphere is, which roles exist and how to sign in.",
        },
        icon="bi-rocket",
        order=10,
    ),
    HelpTopic(
        slug="language-setting",
        group="getting-started",
        title={"de": "Sprache ändern", "en": "Change language"},
        summary={
            "de": "Deutsch oder Englisch wählen – im Kopfbereich jeder Seite und in den Apps.",
            "en": "Choose German or English – in the header of every page and in the apps.",
        },
        icon="bi-translate",
        order=12,
    ),
    HelpTopic(
        slug="gamedays",
        group="spielbetrieb",
        title={"de": "Spieltage", "en": "Gamedays"},
        summary={
            "de": "Spielpläne, Ergebnisse und der Tagesstatus eines Spieltags.",
            "en": "Schedules, results and the day status of a gameday.",
        },
        icon="bi-calendar-event",
        order=10,
    ),
    HelpTopic(
        slug="team-applications",
        group="spielbetrieb",
        title={
            "de": "Team-Anmeldung zu Spieltagen",
            "en": "Team applications for gamedays",
        },
        summary={
            "de": "Teams bewerben sich innerhalb eines Anmeldefensters um die Teilnahme an einem Spieltag; die Organisation plant danach nach Eingangsreihenfolge.",
            "en": "Teams apply to take part in a gameday inside an application window; the organizer schedules in application order afterwards.",
        },
        icon="bi-people",
        order=12,
    ),
    HelpTopic(
        slug="league-tables",
        group="spielbetrieb",
        title={"de": "Ligatabellen", "en": "League tables"},
        summary={
            "de": "Platzierungen je Liga und Saison, automatisch berechnet.",
            "en": "Standings per league and season, calculated automatically.",
        },
        icon="bi-table",
        order=20,
    ),
    HelpTopic(
        slug="teams-officials",
        group="spielbetrieb",
        title={"de": "Teams & Offizielle", "en": "Teams & Officials"},
        summary={
            "de": "Kader, Pässe und Schiedsrichter-Einsätze.",
            "en": "Rosters, passes and officials assignments.",
        },
        icon="bi-people",
        order=30,
    ),
    HelpTopic(
        slug="clubs",
        group="spielbetrieb",
        title={"de": "Vereine", "en": "Clubs"},
        summary={
            "de": "Die öffentliche Vereinsseite: Profil, Spielort, Kennzahlen, alle Teams, Spielgemeinschaften und die Schiedsrichter des Vereins; der Vereinsmanager, Liga-Admins und Staff sehen den Änderungsverlauf, bearbeiten die Vereinsdaten und ordnen Schiedsrichter innerhalb des Vereins oder seiner Spielgemeinschaften um.",
            "en": "The public club page: profile, venue, key figures, all teams, Spielgemeinschaften and the club's referees; the club manager, league admins and staff can open the change history, edit club data and reassign referees within the club or its Spielgemeinschaften.",
        },
        icon="bi-shield",
        order=35,
    ),
    HelpTopic(
        slug="associations",
        group="spielbetrieb",
        title={"de": "Verbände", "en": "Associations"},
        summary={
            "de": "Die öffentliche Verbandsseite mit Ligen, Mitgliedsvereinen, Schiedsrichtern und Verlauf sowie die Verbands-Officials-Liste; Verbände verwalten ihre Rollen selbst.",
            "en": "The public association page with leagues, member clubs, officials and history, plus the association officials list; associations manage their own roles.",
        },
        icon="bi-diagram-3",
        order=38,
    ),
    HelpTopic(
        slug="live-ticker",
        group="funktionen",
        title={"de": "Liveticker", "en": "Live ticker"},
        summary={
            "de": "Live-Ergebnisse und Spielverlauf eines Spieltags, ohne Neuladen.",
            "en": "Live scores and play-by-play for a gameday, without reloading.",
        },
        icon="bi-broadcast-pin",
        order=15,
    ),
    HelpTopic(
        slug="fan-notifications",
        group="funktionen",
        title={"de": "Benachrichtigungen & Kalender", "en": "Notifications & calendar"},
        summary={
            "de": "Teams folgen, Push-Nachrichten und Spieltage als Kalender abonnieren.",
            "en": "Follow teams, receive push alerts and subscribe to gamedays in your calendar.",
        },
        icon="bi-bell",
        order=16,
    ),
    HelpTopic(
        slug="notifications",
        group="funktionen",
        title={"de": "Benachrichtigungen in der App", "en": "In-app notifications"},
        summary={
            "de": "Glocke, Posteingang und E-Mail-Schalter für Aufgaben und Änderungen im Konto.",
            "en": "Bell, inbox and email switches for tasks and changes in your account.",
        },
        icon="bi-inbox",
        order=17,
    ),
    HelpTopic(
        slug="roles-permissions",
        group="funktionen",
        title={
            "de": "Rollen & Rechte vergeben",
            "en": "Granting roles & permissions",
        },
        summary={
            "de": "Wie Liga-Admins, Vereinsmanager und Teammanager Rollen und einzelne Rechte vergeben, einladen und entziehen.",
            "en": "How league admins, club managers and team managers grant roles and single rights, invite people and revoke access.",
        },
        icon="bi-shield-lock",
        order=18,
    ),
    HelpTopic(
        slug="league-dashboard",
        group="spielbetrieb",
        title={"de": "Liga-Dashboard", "en": "League dashboard"},
        summary={
            "de": "Die Ligaseite mit kommenden und vergangenen Spieltagen, Tabelle, Teams und Statistiken auf einen Blick.",
            "en": "The league page at a glance: upcoming and past gamedays, table, teams and statistics.",
        },
        icon="bi-grid-1x2",
        order=11,
    ),
    HelpTopic(
        slug="team-dashboard",
        group="spielbetrieb",
        title={"de": "Teamseite", "en": "Team dashboard"},
        summary={
            "de": "Die öffentliche Seite eines Teams: nächstes Spiel, Kennzahlen, Kader, Spieltage und Tabelle.",
            "en": "A team's public page: next game, key figures, roster, gamedays and table.",
        },
        icon="bi-person-badge",
        order=13,
    ),
    HelpTopic(
        slug="flagfun-registrations",
        group="spielbetrieb",
        title={
            "de": "Flag-&-Fun-Turnieranmeldung",
            "en": "Flag & Fun tournament registration",
        },
        summary={
            "de": "Teams melden sich für Flag-&-Fun-Turniere außerhalb des AFVD-Spielbetriebs an; der Landesverband sieht die Meldungen seiner Teams.",
            "en": "Teams register for Flag & Fun tournaments outside AFVD play; the state association sees its teams' registrations.",
        },
        icon="bi-flag",
        order=14,
    ),
    HelpTopic(
        slug="share-widget",
        group="funktionen",
        title={"de": "Website einbinden", "en": "Embed on your website"},
        summary={
            "de": "Spielplan, Ergebnisse und Tabellen per Widget auf der eigenen Website zeigen.",
            "en": "Show fixtures, results and tables on your own site with the widget.",
        },
        icon="bi-code-slash",
        order=20,
        video="https://www.youtube.com/embed/PzINW_SXlDU",
        tutorial="https://github.com/dachrisch/leaguesphere/blob/master/docs/topics/features/share-widget/overview.md",
    ),
    HelpTopic(
        slug="gameday-designer",
        group="funktionen",
        title={"de": "Gameday Designer", "en": "Gameday Designer"},
        summary={
            "de": "Spielpläne mit geführtem Start und wiederverwendbaren Vorlagen erstellen.",
            "en": "Build schedules with a guided start and reusable templates.",
        },
        icon="bi-diagram-3",
        order=30,
        video="https://www.youtube.com/embed/Ek3yec2hqK0",
        tutorial="https://github.com/dachrisch/leaguesphere/blob/master/docs/topics/features/gameday-designer/gameday-designer.md",
    ),
    HelpTopic(
        slug="referee-import",
        group="funktionen",
        title={
            "de": "Schiedsrichter-Meldungen importieren",
            "en": "Referee report import",
        },
        summary={
            "de": "Selbst gemeldete Spiele der Offiziellen prüfen und importieren.",
            "en": "Review and import officials' self-reported games.",
        },
        icon="bi-file-earmark-arrow-up",
        order=40,
        video="https://www.youtube.com/embed/AUg1Jn_jy1E",
    ),
    HelpTopic(
        slug="live-status",
        group="funktionen",
        title={"de": "Live-Status heute", "en": "Today's live status"},
        summary={
            "de": "Auf einen Blick sehen, welche Spieltage heute anstehen oder gerade laufen.",
            "en": "See at a glance which gamedays are upcoming or live today.",
        },
        icon="bi-broadcast",
        order=50,
        video="https://www.youtube.com/embed/NO2BNJ38jc8",
    ),
    HelpTopic(
        slug="running-a-gameday",
        group="spielbetrieb",
        title={"de": "Liga & Spieltag verwalten", "en": "Running a gameday"},
        summary={
            "de": "Einen Spieltag mit dem Gameday Designer anlegen, Teams und Felder festlegen und den Spielplan veröffentlichen.",
            "en": "Create a gameday with the Gameday Designer, set teams and fields, and publish the schedule.",
        },
        icon="bi-clipboard-plus",
        order=5,
        video="https://www.youtube.com/embed/Ek3yec2hqK0",
    ),
    HelpTopic(
        slug="roster",
        group="funktionen",
        title={"de": "Roster", "en": "Roster"},
        summary={
            "de": "Spieler:innen im Kader pflegen: Trikotnummer, Saison, Austritt, Verlauf und Transfers.",
            "en": "Maintain a team's roster: jersey, season, leaving, history and transfers.",
        },
        icon="bi-people-fill",
        order=25,
    ),
    HelpTopic(
        slug="recording-results",
        group="spielbetrieb",
        title={"de": "Ergebnisse erfassen", "en": "Recording results"},
        summary={
            "de": "Auf dem Platz Ergebnisse eintragen: Offizielle, Spielzüge, Halbzeit und Abschluss.",
            "en": "Enter results on game day: officials, plays, halftime and finalization.",
        },
        icon="bi-clipboard-check",
        order=35,
        video="https://www.youtube.com/embed/lW-sky-op6M",
    ),
    HelpTopic(
        slug="venue-map",
        group="spielbetrieb",
        title={"de": "Spielort-Karte", "en": "Venue map"},
        summary={
            "de": "Alle Spielorte der Vereine auf OpenStreetMap, filterbar nach Liga, Saison, Verband und Kategorie.",
            "en": "All club venues on OpenStreetMap, filterable by league, season, association and category.",
        },
        icon="bi-geo-alt",
        order=38,
    ),
    HelpTopic(
        slug="team-leave-rename",
        group="spielbetrieb",
        title={
            "de": "Team verlässt Verein und wird umbenannt",
            "en": "Team leaves a club and is renamed",
        },
        summary={
            "de": "Vereinswechsel und Umbenennung eines Teams mit Genehmigung durch die Liga, Namenshistorie, Verlauf und Moodle-Abgleich.",
            "en": "A team's club change and rename with league approval, name history, audit trail and Moodle sync.",
        },
        icon="bi-arrow-left-right",
        order=37,
    ),
    HelpTopic(
        slug="scorecard-v2",
        group="spielbetrieb",
        title={"de": "Scorecard v2", "en": "Scorecard v2"},
        summary={
            "de": "Die Erfassung am Feld – vom Spieltag über die Vorbereitung bis zum Ergebnis, auch offline.",
            "en": "The field app – from the gameday through preparation to the result, offline included.",
        },
        icon="bi-clipboard2-check",
        order=36,
    ),
    HelpTopic(
        slug="officials-stats",
        group="spielbetrieb",
        title={
            "de": "Offizielle: Übersicht & Statistik",
            "en": "Officials: overview & stats",
        },
        summary={
            "de": "Wer welche Spiele geleitet hat – Übersicht, Bestenliste und alle Einsätze.",
            "en": "Who officiated what – overview, leaderboard and all assignments.",
        },
        icon="bi-bar-chart",
        order=40,
        video="https://www.youtube.com/embed/g9QuDwGZhK8",
    ),
    HelpTopic(
        slug="journey-analytics",
        group="spielbetrieb",
        title={"de": "Auswertungen", "en": "Analytics"},
        summary={
            "de": "Wer welche Funktionen nutzt und wie bereit die Ligen für den Spieltag sind – nur für Staff.",
            "en": "Which features teams use and how ready leagues are for gamedays — staff only.",
        },
        icon="bi-bar-chart-line",
        order=41,
        tutorial="https://github.com/dachrisch/leaguesphere/blob/master/docs/topics/features/roster-management/analytics.md",
    ),
    HelpTopic(
        slug="manage-duties",
        group="spielbetrieb",
        title={"de": "Einsätze selbst verwalten", "en": "Manage your own duties"},
        summary={
            "de": "Offene Einsätze übernehmen, fehlende Spiele nachtragen und eigene Meldungen pflegen.",
            "en": "Claim open assignments, add missing games and maintain your own reports.",
        },
        icon="bi-person-check",
        order=42,
    ),
    HelpTopic(
        slug="dbaccess",
        group="staff",
        title={"de": "Temporärer Datenbankzugang", "en": "Temporary database access"},
        summary={
            "de": "Befristeten Produktionszugang beantragen, freigeben lassen und in DBeaver verbinden.",
            "en": "Request temporary production access, get it approved and connect with DBeaver.",
        },
        icon="bi-database-lock",
        order=10,
        staff_only=True,
        action="dbaccess.request",
    ),
]


def get_topic(slug: str) -> Optional[HelpTopic]:
    for topic in HELP_TOPICS:
        if topic.slug == slug:
            return topic
    return None


def localized(value: Dict[str, str], lang: str) -> str:
    return value.get(lang) or value[DEFAULT_LANGUAGE]


def ordered_topics():
    group_order = {key: meta["order"] for key, meta in HELP_GROUPS.items()}
    return sorted(
        HELP_TOPICS,
        key=lambda topic: (group_order.get(topic.group, 999), topic.order),
    )


def featured_topics():
    return [topic for topic in ordered_topics() if topic.featured]


def visible_to(topic: HelpTopic, user) -> bool:
    """Staff-only topics exist only for those who hold their ``action``
    (R3-9); while the ``misc`` switch is off, for staff users, as before."""
    if not topic.staff_only:
        return True
    if user is None or not user.is_authenticated:
        # nobody refuses an anonymous user more surely: the legacy rule and
        # the kernel both say no, in every mode, so no switch is read
        return False
    # one decision per topic and request: the help pages ask several times
    actor = user_actor(user)
    key = ("help_visible", topic.slug)
    if key not in actor.cache:
        actor.cache[key] = decide(
            actor,
            topic.action,
            legacy=lambda: bool(getattr(user, "is_staff", False)),
        )
    return actor.cache[key]
