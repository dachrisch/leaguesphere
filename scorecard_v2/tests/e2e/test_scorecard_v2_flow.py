"""End-to-end walk through /scorecard/v2/ in a real browser.

Seeds one gameday for today with a single game, logs in as the official whose
crew runs it, and drives the whole flow: gameday → game → preparation → start
confirmation → tracking → touchdown → finalise → result. The API behaviour is
covered by the unit and view tests; this one proves the click path a referee
actually uses.

Two paths matter here, because the preparation refuses incomplete input:

- the happy path, with a full crew and the three start fields chosen, needs
  exactly two taps on **Spiel starten** / **Jetzt starten**;
- a game without a crew cannot be started at all: the sheet names the missing
  positions and nothing leaves the device.
"""

import os

# Must be set before any Django imports: the test writes through the ORM while
# the live server serves the same database in another thread.
os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"

import re

import pytest
from django.contrib.auth import get_user_model
from playwright.sync_api import Page, expect

from gamedays.models import GameSetup, Gameday, Gameinfo, Team, TeamLog
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import (
    GameinfoFactory,
    GameOfficialFactory,
    GameresultFactory,
    TeamFactory,
)
from officials.tests.setup_factories.factories_officials import (
    OfficialFactory,
    OfficialLicenseFactory,
    OfficialLicenseHistoryFactory,
)

USERNAME = "scorecardv2official"
PASSWORD = "password123"

# The game list and the rest of the scorecard show the resolved display name
# (`Team.description` here); the stored log keeps `Team.name` as its short
# alias. Keeping them different is what catches a screen that shows one name
# but resolves the other — the endpoint rejects an unknown name with a 400 and
# the game never opens.
HOME_NAME = "Heimteam Nord"
HOME_DESCRIPTION = "Heimteam Nord e.V."
AWAY_NAME = "Gastteam Sued"
AWAY_DESCRIPTION = "Gastteam Sued e.V."

JERSEY = 7

# The four positions the built-in crew configuration requires (Scorecard Judge
# is the optional fifth). The start refuses an empty required slot, so the game
# needs one official per position or the confirmation blocks it.
REQUIRED_POSITIONS = ["Referee", "Down Judge", "Field Judge", "Side Judge"]
CREW_NAMES = [
    ("Michael", "Klein"),
    ("Anna", "Richter"),
    ("Tom", "Weber"),
    ("Sabine", "Lang"),
]


def _seed_crew(game: Gameinfo, team: Team) -> None:
    """A complete crew whose licences are valid today.

    `GET /api/officials/team/<id>/list` resolves each official's licence from
    the F1-F4 history, and an F2 course dated today is valid for 365 days — so
    the preparation shows no licence warning and the start stays a plain
    two-tap confirmation. The officials must belong to the game's officials
    team, because that is the list the screen loads.
    """
    license_f2 = OfficialLicenseFactory(name="F2")
    for position, (first_name, last_name) in zip(REQUIRED_POSITIONS, CREW_NAMES):
        official = OfficialFactory(
            first_name=first_name, last_name=last_name, team=team
        )
        OfficialLicenseHistoryFactory(license=license_f2, official=official)
        GameOfficialFactory(gameinfo=game, position=position, official=official)


def _seed_game_today(with_crew: bool = True) -> Gameinfo:
    """A planned game today whose crew team is the logged-in official's.

    The games list asks `GET /api/gameday/<id>/officials/<team>` with the
    username as `team`, and the backend matches it against the *name* of the
    game's officials team.
    """
    db_setup = DBSetup()
    gameday = db_setup.create_empty_gameday()
    gameday.status = Gameday.STATUS_PUBLISHED
    gameday.save()

    crew = TeamFactory(
        name=f"Crew {USERNAME}",
        description="Crew of the scorecard v2 e2e official",
    )
    game = GameinfoFactory(
        gameday=gameday,
        field=1,
        scheduled="10:00",
        stage="Vorrunde",
        standing="Spiel 1",
        status=Gameinfo.STATUS_PUBLISHED,
        officials=crew,
    )
    GameresultFactory(
        gameinfo=game,
        team=TeamFactory(name=HOME_NAME, description=HOME_DESCRIPTION),
        isHome=True,
    )
    GameresultFactory(
        gameinfo=game,
        team=TeamFactory(name=AWAY_NAME, description=AWAY_DESCRIPTION),
        isHome=False,
    )
    if with_crew:
        _seed_crew(game, crew)
    return game


def _possession_button(page: Page, team_name: str):
    """The team row is the possession control: its name carries the score."""
    return page.get_by_role("button", name=re.compile(rf"^{re.escape(team_name)}, "))


def _login(page: Page, live_server_url: str) -> None:
    get_user_model().objects.create_user(
        username=USERNAME, password=PASSWORD, email="official@example.com"
    )
    page.goto(f"{live_server_url}/login/")
    page.fill('input[name="username"]', USERNAME)
    page.fill('input[name="password"]', PASSWORD)
    page.click('button[type="submit"]')
    # Session auth redirects to the home page; the flow starts from v2 itself.
    expect(page).not_to_have_url(re.compile(r"/login/$"))


def _open_game(page: Page, live_server_url: str, gameday_name: str) -> None:
    """Gameday list → games → preparation, the tap path from the help topic."""
    page.goto(f"{live_server_url}/scorecard/v2/")
    expect(page.get_by_role("heading", name="Meine Spieltage")).to_be_visible(
        timeout=20000
    )
    page.locator("button.day-card", has_text=gameday_name).click()

    expect(page.get_by_role("heading", name=gameday_name)).to_be_visible(timeout=20000)
    rows = page.locator("button.game-row")
    expect(rows).to_have_count(1)
    expect(rows.first).to_contain_text(HOME_DESCRIPTION)
    expect(rows.first).to_contain_text(AWAY_DESCRIPTION)
    rows.first.click()

    expect(page.get_by_role("heading", name="Spiel vorbereiten")).to_be_visible(
        timeout=20000
    )
    expect(page.get_by_role("heading", name="Offizielle")).to_be_visible()


def _choose_start_fields(page: Page) -> None:
    """Toss, first possession and direction: no default, all three required.

    The segment buttons are `role="group"` with the screen's own labels, and
    each option is named like the team it stores (the list's description).
    """
    page.get_by_role("group", name="Münzwurf gewonnen von").get_by_role(
        "button", name=HOME_DESCRIPTION, exact=True
    ).click()
    page.get_by_role("group", name="Erster Ballbesitz").get_by_role(
        "button", name=HOME_DESCRIPTION, exact=True
    ).click()
    # The arrow pointing at the attacked end zone is a drawn SVG, so the
    # button's accessible name is just the end zone it names. The game is
    # played along the north–south axis; Nord is the left end of the field.
    page.get_by_role("group", name="Spielrichtung").get_by_role(
        "button", name="Nord", exact=True
    ).click()


def _tap_start(page: Page):
    """First tap: opens the confirmation sheet, writes nothing."""
    page.get_by_role("button", name="Spiel starten").click()
    sheet = page.get_by_role("dialog", name="Spiel starten")
    expect(sheet).to_be_visible()
    return sheet


@pytest.mark.query_assertion_exempt(
    "Playwright browser flow; query budgets belong to the Django suites"
)
@pytest.mark.django_db(transaction=True)
def test_scorecard_v2_flow_from_gameday_to_result(live_server, page: Page):
    game = _seed_game_today()
    gameday_name = game.gameday.name

    _login(page, live_server.url)
    _open_game(page, live_server.url, gameday_name)
    # The seeded crew counts as complete: no required slot is empty, so the only
    # thing between the tap and the game is the confirmation.
    expect(page.get_by_text("4/4 besetzt", exact=True)).to_be_visible()
    _choose_start_fields(page)

    # ---- Start: confirmation, then officials, setup, possession and the log.
    sheet = _tap_start(page)
    # The sheet restates the crew it is about to write, and no licence warning
    # is in the way: the footer starts instead of asking "Trotzdem starten".
    expect(sheet.get_by_text("Michael Klein")).to_be_visible()
    expect(sheet.locator(".startlic-ok")).to_have_count(len(REQUIRED_POSITIONS))
    expect(sheet.get_by_text("F2 gültig", exact=True)).to_have_count(
        len(REQUIRED_POSITIONS)
    )
    expect(sheet.get_by_text("Lizenz ist nicht gültig")).to_have_count(0)
    expect(sheet.get_by_role("button", name="Trotzdem starten")).to_have_count(0)
    # At phone width the name and licence status wrap inside their row.
    page.set_viewport_size({"width": 360, "height": 640})
    for row in sheet.locator(".startrow").all():
        assert row.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        box = row.bounding_box()
        assert box is not None and box["x"] >= 0 and box["x"] + box["width"] <= 361
    page.set_viewport_size({"width": 1280, "height": 720})
    sheet.get_by_role("button", name="Jetzt starten").click()

    expect(page.get_by_role("heading", name="Feld 1 · Vorrunde")).to_be_visible(
        timeout=30000
    )
    expect(page.get_by_role("dialog")).to_have_count(0)
    # The team row is the possession control; its pressed state proves the
    # opening possession was accepted (the list label would have 400'd).
    possessing = _possession_button(page, HOME_DESCRIPTION)
    expect(possessing).to_be_visible()
    expect(possessing).to_have_attribute("aria-pressed", "true")

    # ---- Touchdown without a roster: the numeric fallback. ----------------
    page.set_viewport_size({"width": 1024, "height": 768})
    page.locator("button.tdbtn").click()
    touchdown_sheet = page.get_by_role("dialog", name="Wer hat gepunktet?")
    expect(touchdown_sheet).to_be_visible()
    # On a tablet the same sheet is a centred dialog, not a phone bottom sheet:
    # 680px wide, centred in the 1024px viewport.
    tablet = touchdown_sheet.bounding_box()
    assert tablet is not None
    assert 640 <= tablet["width"] <= 700, tablet
    assert abs(tablet["x"] + tablet["width"] / 2 - 512) <= 2, tablet
    # A phone keeps the anchored sheet, flush with the bottom edge.
    page.set_viewport_size({"width": 390, "height": 844})
    # The numeric fields must not clip their digits at phone width
    # (meeting 2026-11-05, 21:02): two digits at `--fs-xl` fit the box.
    for label in (r"^Trikotnummer", r"^Raumgewinn"):
        field = touchdown_sheet.get_by_role("textbox", name=re.compile(label))
        field.fill("99")
        assert field.evaluate("el => el.scrollWidth <= el.clientWidth + 1"), label
        field.fill("")
    phone = touchdown_sheet.bounding_box()
    assert phone is not None
    assert abs(phone["x"]) <= 1, phone
    assert abs(phone["width"] - 390) <= 1, phone
    assert abs(phone["y"] + phone["height"] - 844) <= 2, phone

    # A team is one row: possession left, its timeout right, both at least one
    # touch target (44 px) high and never stacked (meeting 2026-11-07).
    possession = _possession_button(page, HOME_DESCRIPTION)
    team_timeout = page.get_by_role(
        "button", name=f"Auszeit {HOME_DESCRIPTION}", exact=True
    )
    for target, label in ((possession, "possession"), (team_timeout, "timeout")):
        box = target.bounding_box()
        assert box is not None, label
        assert box["height"] >= 44, (label, box)
        assert box["width"] >= 44, (label, box)
    possession_box = possession.bounding_box()
    timeout_box = team_timeout.bounding_box()
    assert possession_box is not None and timeout_box is not None
    # side by side: same row, the timeout to the right of the possession button.
    # Their heights differ when the name wraps, so compare the row centres.
    assert (
        abs(
            (possession_box["y"] + possession_box["height"] / 2)
            - (timeout_box["y"] + timeout_box["height"] / 2)
        )
        <= 2
    ), (possession_box, timeout_box)
    assert timeout_box["x"] >= possession_box["x"] + possession_box["width"] - 1, (
        possession_box,
        timeout_box,
    )
    # The two teams are separate groups: the other team's possession button
    # starts at least 8px after this team's timeout ends, so one tap cannot
    # slip from a timeout into the other side's possession button.
    away_possession = _possession_button(page, AWAY_DESCRIPTION)
    away_box = away_possession.bounding_box()
    assert away_box is not None
    gap = away_box["x"] - (timeout_box["x"] + timeout_box["width"])
    assert gap >= 8, (gap, timeout_box, away_box)
    page.set_viewport_size({"width": 1024, "height": 768})
    # No passcheck ran for this gameday, so there is no jersey grid — the sheet
    # must offer the number field instead of blocking the game.
    # Two numeric fields live in the sheet now (jersey and yards): pick the
    # jersey one by its label.
    number = touchdown_sheet.get_by_role("textbox", name=re.compile(r"^Trikotnummer"))
    expect(number).to_be_visible()
    number.fill(str(JERSEY))
    touchdown_sheet.get_by_role("button", name="Speichern").click()

    # The touchdown is saved alone; the extra point is asked after the try,
    # in the touchdown button's place, with nothing pre-selected.
    extra_point = page.get_by_role("group", name=f"Extrapunkt {HOME_DESCRIPTION}")
    expect(extra_point).to_be_visible(timeout=20000)
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(
        page.get_by_text(f"Touchdown {HOME_DESCRIPTION}", exact=True)
    ).to_be_visible()
    extra_point.get_by_role("button", name="+1").click()
    # The result opens the jersey step: the person who converted is selectable
    # and the touchdown's scorer is pre-filled. This gameday has no roster, so
    # the step is the numeric field; the QB field sits beside it.
    pat_sheet = page.get_by_role("dialog", name=f"Extrapunkt {HOME_DESCRIPTION}")
    expect(pat_sheet).to_be_visible()
    expect(pat_sheet.get_by_role("textbox", name=re.compile(r"^Trikot"))).to_have_value(
        str(JERSEY)
    )
    pat_sheet.get_by_role("button", name="Speichern").click()
    expect(
        page.get_by_text(f"1 Extrapunkt {HOME_DESCRIPTION}", exact=True)
    ).to_be_visible(timeout=20000)
    expect(page.get_by_text(f"#{JERSEY}", exact=True).first).to_be_visible()
    expect(
        page.get_by_role("region", name="Spielstand").get_by_text("7", exact=True)
    ).to_be_visible()

    # ---- Finalise: both captains, then the result. ------------------------
    page.get_by_role("button", name="Spiel beenden").click()
    expect(page.get_by_role("heading", name="Spielende")).to_be_visible(timeout=20000)
    page.fill("#captain-home", "Nord")
    page.fill("#captain-away", "Sued")
    confirm = page.locator("button.captainconfirm")
    expect(confirm).to_have_count(2)
    confirm.nth(0).click()
    confirm.nth(1).click()
    page.get_by_role("button", name="Ergebnis abschicken").click()

    expect(page.get_by_role("heading", name="Ergebnis gesendet")).to_be_visible(
        timeout=30000
    )
    expect(page.get_by_text("Spiel beendet")).to_be_visible()

    game.refresh_from_db()
    assert game.status.strip().lower() == "beendet"
    touchdown = TeamLog.objects.filter(gameinfo=game, event="Touchdown", player=JERSEY)
    assert touchdown.count() == 1


@pytest.mark.query_assertion_exempt(
    "Playwright browser flow; query budgets belong to the Django suites"
)
@pytest.mark.django_db(transaction=True)
def test_scorecard_v2_start_is_refused_without_a_crew(live_server, page: Page):
    """The confirmation refuses instead of starting: the crew is empty.

    This is the prepared-but-incomplete game the review asked for: the sheet
    names the missing positions and the missing start fields, its action stays
    disabled, and closing it leaves the app — and the database — untouched.
    """
    game = _seed_game_today(with_crew=False)
    gameday_name = game.gameday.name

    _login(page, live_server.url)
    _open_game(page, live_server.url, gameday_name)

    sheet = _tap_start(page)

    # The reasons live in the sheet's live region, at the top of the body.
    blockers = sheet.get_by_role("alert")
    expect(blockers).to_be_visible()
    expect(blockers).to_contain_text("Start nicht möglich")
    expect(blockers).to_contain_text(
        "Offizielle: Schiedsrichter fehlt – die Liga verlangt diese Position."
    )
    expect(blockers).to_contain_text("Münzwurf gewonnen von: keine Mannschaft gewählt.")
    expect(blockers).to_contain_text("Erster Ballbesitz: keine Mannschaft gewählt.")
    expect(blockers).to_contain_text("Spielrichtung: keine Seite gewählt.")

    blocked = sheet.get_by_role("button", name="Angaben fehlen")
    expect(blocked).to_be_disabled()
    expect(sheet.get_by_role("button", name="Jetzt starten")).to_have_count(0)

    sheet.get_by_role("button", name="Schließen").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    # Nothing left the device: a write would have opened tracking (the start
    # navigates on success), so the preparation still being on screen is the
    # visible proof. The database check below makes it explicit.
    expect(page.get_by_role("heading", name="Spiel vorbereiten")).to_be_visible()
    expect(page.get_by_role("button", name="Spiel starten")).to_be_enabled()

    assert not GameSetup.objects.filter(gameinfo=game).exists()
    game.refresh_from_db()
    assert game.status.strip().lower() != "beendet"


def _box(page: Page, selector: str) -> dict:
    box = page.locator(selector).first.bounding_box()
    assert box is not None, selector
    return box


@pytest.mark.query_assertion_exempt(
    "Playwright browser flow; query budgets belong to the Django suites"
)
@pytest.mark.django_db(transaction=True)
def test_scorecard_v2_tracking_scales_on_large_desktops(live_server, page: Page):
    """A large desktop gets the whole app scaled up, not stretched tiles.

    The wide layout is designed for 1376×860; a screen with room for a larger
    copy scales every screen as a whole, and the action tiles keep their size
    instead of sharing out the free height. Nothing scrolls at any step.
    """
    game = _seed_game_today()

    page.set_viewport_size({"width": 1440, "height": 1200})
    _login(page, live_server.url)
    _open_game(page, live_server.url, game.gameday.name)
    _choose_start_fields(page)
    _tap_start(page).get_by_role("button", name="Jetzt starten").click()
    expect(page.locator("button.tdbtn")).to_be_visible(timeout=30000)

    for width, height, scale in [
        (1440, 1200, 1),
        (1920, 1200, 1.25),
        (2560, 1440, 1.5),
        (3840, 2160, 2),
    ]:
        page.set_viewport_size({"width": width, "height": height})
        zoom = page.evaluate("() => getComputedStyle(document.body).zoom")
        assert float(zoom) == scale, (width, height, zoom)

        tile = _box(page, ".tracking .action")
        grid = _box(page, ".tracking .action-grid")
        end = _box(page, ".tracking .tracking-end")
        # A tile is at most 116 design px tall, however much height is free.
        assert tile["height"] <= 116 * scale + 1, (width, tile)
        # Halbzeit / Spiel beenden follow the grid instead of the screen edge.
        gap = end["y"] - (grid["y"] + grid["height"])
        assert 0 <= gap <= 32 * scale, (width, gap)
        # The shell fills the viewport exactly: no page scroll, no blank band.
        shell = _box(page, ".app-shell")
        assert abs(shell["y"] + shell["height"] - height) <= 2, (width, shell)
        scroll = page.evaluate("() => document.scrollingElement.scrollHeight")
        assert scroll <= height + 1, (width, scroll)


# How many line boxes an element's text occupies: the tops of its text nodes'
# rects (element boxes such as an icon would count as lines of their own).
TEXT_LINE_COUNT = """el => {
  const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
  const tops = new Set();
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const range = document.createRange();
    range.selectNodeContents(node);
    for (const rect of range.getClientRects()) {
      if (rect.width > 0) tops.add(Math.round(rect.top));
    }
  }
  return tops.size;
}"""


TWO_STEP_SIZES = [
    (390, 844),
    (900, 700),
    (1024, 768),
    (1280, 680),
    (1440, 900),
    (2560, 1440),
]


def _boxes(page: Page, button, sizes) -> dict:
    boxes = {}
    for width, height in sizes:
        page.set_viewport_size({"width": width, "height": height})
        box = button.evaluate("""el => {
                const root = el.closest('.tracking-layout');
                root.scrollTop = 0;
                root.scrollLeft = 0;
                const layout = root.getBoundingClientRect();
                const rect = el.getBoundingClientRect();
                return {
                    x: rect.x - layout.x,
                    y: rect.y - layout.y,
                    width: rect.width,
                    height: rect.height,
                };
            }""")
        assert box is not None, (width, height)
        boxes[(width, height)] = box
    return boxes


def _assert_same_boxes(before: dict, after: dict) -> None:
    for size, box in after.items():
        for key in ("x", "y", "width", "height"):
            assert abs(box[key] - before[size][key]) <= 1, (size, key, before, box)


@pytest.mark.query_assertion_exempt(
    "Playwright browser flow; query budgets belong to the Django suites"
)
@pytest.mark.django_db(transaction=True)
def test_scorecard_v2_two_step_buttons_keep_their_box(live_server, page: Page):
    """The first tap arms a button in place; the second runs its second action.

    1st Down offers the jersey on its second tap, in the same box as before at
    every layout step, with the label on one line. Halbzeit is no longer a
    two-step button: it opens the half-time dialog (with the score and the
    second-half facts).
    """
    game = _seed_game_today()

    page.set_viewport_size({"width": 1440, "height": 900})
    _login(page, live_server.url)
    _open_game(page, live_server.url, game.gameday.name)
    _choose_start_fields(page)
    _tap_start(page).get_by_role("button", name="Jetzt starten").click()
    expect(page.locator("button.tdbtn")).to_be_visible(timeout=30000)

    # ---- Halbzeit: the button opens the confirmation dialog now. ---------
    halftime = page.locator("button.halfbtn")
    page.set_viewport_size({"width": 1440, "height": 900})
    halftime.click()
    dialog = page.get_by_role("dialog", name="Halbzeit")
    expect(dialog).to_be_visible()
    expect(dialog.get_by_text("Ballbesitz 2. Halbzeit")).to_be_visible()
    expect(dialog.get_by_role("button", name="Halbzeit starten")).to_be_visible()
    dialog.get_by_role("button", name="Schließen").click()
    expect(page.get_by_text("1. Halbzeit")).to_be_visible()

    # ---- 1st Down: saved on the first tap, the jersey on the second. ------
    page.set_viewport_size({"width": 1440, "height": 900})
    # By its shortcut key, not by position: the tile list grows.
    first = page.locator('.tracking .action-grid > .action:has(kbd[data-key="8"])')
    unarmed = _boxes(page, first, TWO_STEP_SIZES)
    page.set_viewport_size({"width": 1440, "height": 900})
    first.click()
    expect(first).to_contain_text("Nr. ergänzen", timeout=20000)
    armed = _boxes(page, first, TWO_STEP_SIZES)
    _assert_same_boxes(unarmed, armed)
    for width, height in TWO_STEP_SIZES:
        page.set_viewport_size({"width": width, "height": height})
        assert first.evaluate(TEXT_LINE_COUNT) == 1, (width, height)
    first.click()
    expect(page.get_by_role("dialog", name="First Down")).to_be_visible()
