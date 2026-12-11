"""Legacy rows for the expand-phase copy tests.

The rows are written through *passcheck's* models on purpose: R1 copies from
passcheck's frozen tables into roster's own tables, so a fixture that built
roster rows would prove nothing. Primary keys are chosen sparse (and far above
1) so the copy's "preserve the pk" behaviour is visible in the assertions.
"""

from datetime import date, datetime, timezone

from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    PersonFactory,
    SeasonFactory,
    TeamFactory,
    UserFactory,
)
from passcheck.models import (
    Player,
    Playerlist,
    PlayerlistGameday,
    PlayerlistTransfer,
)

# Sparse legacy ids: a copy that let the database assign pks would produce
# 1, 2, 3 and fail the assertion instead of silently renumbering.
PLAYER_IDS = (4711, 4712)
PLAYERLIST_IDS = (9101, 9102)
GAMEDAY_LINK_ID = 3701
TRANSFER_ID = 5151

TRANSFER_CREATED_AT = datetime(2024, 5, 1, 12, 30, tzinfo=timezone.utc)


def create_legacy_roster():
    """Two players with one roster entry each, one participation, one transfer."""
    team = TeamFactory(name="Legacy roster team")
    other_team = TeamFactory(name="Legacy receiving team")
    gameday = GamedayFactory(season=SeasonFactory())
    approver = UserFactory(username="legacy-approver")

    person_a = PersonFactory(first_name="Lena", last_name="Legacy")
    person_b = PersonFactory(first_name="Milo", last_name="Legacy")
    player_a = Player.objects.create(
        pk=PLAYER_IDS[0], person=person_a, pass_number="1000001"
    )
    player_b = Player.objects.create(
        pk=PLAYER_IDS[1], person=person_b, pass_number="1000002"
    )

    entry_a = Playerlist.objects.create(
        pk=PLAYERLIST_IDS[0],
        team=team,
        player=player_a,
        jersey_number=7,
        joined_on=date(2023, 3, 1),
    )
    entry_b = Playerlist.objects.create(
        pk=PLAYERLIST_IDS[1],
        team=team,
        player=player_b,
        jersey_number=8,
        joined_on=date(2023, 3, 1),
        left_on=date(2024, 2, 1),
    )

    participation = PlayerlistGameday.objects.create(
        pk=GAMEDAY_LINK_ID, playerlist=entry_a, gameday=gameday, gameday_jersey=17
    )

    transfer = PlayerlistTransfer.objects.create(
        pk=TRANSFER_ID,
        current_team=entry_a,
        new_team=other_team,
        approved_by=approver,
        status="pending",
        note="legacy transfer",
    )
    # auto_now_add would otherwise overwrite the value on create; the copy must
    # still carry the *stored* timestamp across.
    PlayerlistTransfer.objects.filter(pk=TRANSFER_ID).update(
        created_at=TRANSFER_CREATED_AT
    )

    return {
        "team": team,
        "other_team": other_team,
        "gameday": gameday,
        "approver": approver,
        "players": (player_a, player_b),
        "entries": (entry_a, entry_b),
        "participation": participation,
        "transfer": transfer,
    }
