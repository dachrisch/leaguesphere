import pytest

from gamedays.models import Club, Team, TeamCategory


@pytest.fixture
def teams(db):
    return [
        Team.objects.create(name="Nürnberg Renegades", description="Nürn"),
        Team.objects.create(name="Erlangen Sharks", description="Erl"),
    ]


# query-assertion-exempt: payload contract; the directory endpoint's cost is not under test here
def test_teams_endpoint_is_public_and_lists_teams(client, teams):
    response = client.get("/api/teams/")
    assert response.status_code == 200
    names = {team["name"] for team in response.json()["results"]}
    assert {"Nürnberg Renegades", "Erlangen Sharks"} <= names


# query-assertion-exempt: payload contract; the directory endpoint's cost is not under test here
def test_team_payload_has_id_name_description_logo(client, teams):
    response = client.get("/api/teams/")
    item = response.json()["results"][0]
    assert set(item.keys()) == {
        "id",
        "name",
        "description",
        "logo",
        "club",
        "club_name",
        "category",
        "category_label",
        "fan_name",
        "former_names",
    }
    assert item["id"]
    assert item["logo"] is None


# query-assertion-exempt: payload contract; the directory endpoint's cost is not under test here
def test_team_payload_carries_the_club_display(client, teams):
    club = Club.objects.create(name="Renegades Club")
    teams[0].club = club
    teams[0].category = TeamCategory.YOUTH_U13
    teams[0].save()

    response = client.get("/api/teams/", {"search": "Renegades"})
    item = response.json()["results"][0]

    assert item["club"] == club.pk
    assert item["club_name"] == "Renegades Club"
    assert item["category"] == "u13"
    assert item["category_label"] == str(
        dict(TeamCategory.choices)[TeamCategory.YOUTH_U13]
    )
    assert item["fan_name"].startswith("Renegades Club")


# query-assertion-exempt: payload contract; the directory endpoint's cost is not under test here
def test_team_payload_follows_the_fan_display_hierarchy(client, teams):
    club = Club.objects.create(name="SV BVB 49 e.V.", display_name="Lichtenberg Lions")
    teams[0].club = club
    teams[0].category = TeamCategory.YOUTH_U13
    teams[0].save()
    response = client.get("/api/teams/", {"search": "Renegades"})
    item = response.json()["results"][0]
    assert item["club_name"] == "Lichtenberg Lions"
    assert item["fan_name"] == "Lichtenberg Lions U13"

    teams[0].display_name = "Lichtenberg Lions II"
    teams[0].save()
    item = client.get("/api/teams/", {"search": "Renegades"}).json()["results"][0]
    assert item["fan_name"] == "Lichtenberg Lions II"


# query-assertion-exempt: payload contract; the directory endpoint's cost is not under test here
def test_team_payload_falls_back_to_description_without_club(client, teams):
    Team.objects.filter(pk=teams[1].pk).update(is_sg=True, club=None)
    response = client.get("/api/teams/", {"search": "Erl"})
    item = response.json()["results"][0]

    assert item["club"] is None
    assert item["club_name"] == item["description"]
    assert item["category"] == ""
    assert item["category_label"] == ""
    assert item["fan_name"] == item["description"]


# query-assertion-exempt: payload contract; the directory endpoint's cost is not under test here
def test_team_search_matches_name(client, teams):
    response = client.get("/api/teams/", {"search": "Renegades"})
    assert [team["name"] for team in response.json()["results"]] == [
        "Nürnberg Renegades"
    ]


# query-assertion-exempt: payload contract; the directory endpoint's cost is not under test here
def test_team_search_matches_description(client, teams):
    response = client.get("/api/teams/", {"search": "Erl"})
    assert [team["name"] for team in response.json()["results"]] == ["Erlangen Sharks"]


# query-assertion-exempt: payload contract; the directory endpoint's cost is not under test here
def test_team_payload_exposes_no_sensitive_fields(client, teams):
    item = client.get("/api/teams/").json()["results"][0]
    assert "location" not in item
    assert "association" not in item
