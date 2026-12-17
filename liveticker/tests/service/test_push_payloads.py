"""The notification text is rendered at send time from resolved values."""

from liveticker.models import PushOutbox
from liveticker.service.push_payloads import milestone_payload

URL = "https://leaguesphere.app/liveticker/v2/gameday/2/game/1/"


def test_a_touchdown_payload_names_the_score_and_the_context():
    payload = milestone_payload(
        PushOutbox.KIND_TOUCHDOWN,
        home="BBS",
        away="VAN",
        home_score=20,
        away_score=14,
        gameday_name="Spieltag am Waldrand",
        url=URL,
    )

    assert payload == {
        "title": "BBS 20:14 VAN",
        "body": "Touchdown · Spieltag am Waldrand",
        "url": URL,
    }


def test_kickoff_and_final_have_their_own_label():
    assert (
        milestone_payload("kickoff", "BBS", "VAN", 0, 0, "Tag", URL)["body"]
        == "Anstoß · Tag"
    )
    assert (
        milestone_payload("final", "BBS", "VAN", 21, 14, "Tag", URL)["body"]
        == "Endstand · Tag"
    )


def test_an_unknown_kind_keeps_its_name():
    assert (
        milestone_payload("overtime", "BBS", "VAN", 21, 21, "Tag", URL)["body"]
        == "overtime · Tag"
    )
