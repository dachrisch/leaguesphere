"""Two leagues, one row each, for the isolation suite (R5-4).

Extends :class:`access.tests.world.World` (two leagues A and B, teams, games,
officials, rollout rows) with the actors and the non-public rows the isolation
probes need. Every seeded row is owned by league A or league B and has a
unique marker (a name or a pk) the probe can look for.
"""

import datetime

from access.tests.world import World
from gameday_designer.models import ScheduleTemplate
from gamedays.models import Gameday, Person
from officials.models import OfficialGamedaySignup
from passcheck.models import (
    PasscheckVerification,
    Player,
    Playerlist,
    PlayerlistTransfer,
)

# The models whose default manager carries a visible_to rule (D12), and so
# the ones the queryset-level isolation test parametrises over. Gameday is the
# one rule there that reads the rollout switch: for the others, turning an area
# on must not widen the set.
VISIBILITY_MODELS = (
    "gamedays.Gameday",
    "passcheck.Player",
    "passcheck.Playerlist",
    "passcheck.PasscheckVerification",
    "passcheck.PlayerlistTransfer",
    "officials.OfficialGamedaySignup",
)


class IsolationWorld(World):
    """``World`` plus a league admin per league and one non-public row each."""

    def __init__(self):
        super().__init__()
        self.la_a = self.user_with("la-a", preset="LEAGUE_ADMIN", league=self.a)
        self.la_b = self.user_with("la-b", preset="LEAGUE_ADMIN", league=self.b)
        self.today = datetime.date.today()

        # Gameday is mixed:status -- a DRAFT is the non-public row. Both are
        # authored by the same third party (the world's author), never by the
        # league admin who probes them: otherwise the admin would already see
        # them in the all-off baseline, and the ON layout would prove nothing.
        self.draft_a = self.make_draft(self.a, "draft-a-marker", self.author)
        self.draft_b = self.make_draft(self.b, "draft-b-marker", self.author)
        self.draft_game_a = self.game(
            self.draft_a, officials=self.x, plays=(self.y, self.z)
        )
        self.draft_game_b = self.game(
            self.draft_b, officials=self.z, plays=(self.x, self.y)
        )

        # ScheduleTemplate is mixed:sharing -- a PRIVATE template is the
        # non-public row; also owned by the third party, so only the switch
        # can show it to a league admin.
        self.template_a = self.make_template(self.a, "template-a-marker", self.author)
        self.template_b = self.make_template(self.b, "template-b-marker", self.author)

        # One row per league for every model whose queryset carries a
        # visible_to rule, so the queryset-level isolation test is generative
        # over the same matrix.
        self.person_a = Person.objects.create(
            first_name="Pia", last_name="Marker", year_of_birth=2001
        )
        self.person_b = Person.objects.create(
            first_name="Bo", last_name="Marker", year_of_birth=2002
        )
        self.player_a = Player.objects.create(
            person=self.person_a, pass_number="111111"
        )
        self.player_b = Player.objects.create(
            person=self.person_b, pass_number="222222"
        )
        self.roster_a = Playerlist.objects.create(
            team=self.x, player=self.player_a, jersey_number=11
        )
        self.roster_b = Playerlist.objects.create(
            team=self.z, player=self.player_b, jersey_number=11
        )
        # user=None: the model's legacy default=1 names a user this world does
        # not create (sqlite tolerates the dangling FK, MySQL does not).
        self.verification_a = PasscheckVerification.objects.create(
            official_name="verify-a-marker", team=self.x, gameday=self.gd, user=None
        )
        self.verification_b = PasscheckVerification.objects.create(
            official_name="verify-b-marker", team=self.z, gameday=self.gd_b, user=None
        )
        self.transfer_a = PlayerlistTransfer.objects.create(
            current_team=self.roster_a, new_team=self.y
        )
        self.transfer_b = PlayerlistTransfer.objects.create(
            current_team=self.roster_b, new_team=self.z
        )
        self.signup_a = OfficialGamedaySignup.objects.create(
            gameday=self.gd, official=self.official
        )
        self.signup_b = OfficialGamedaySignup.objects.create(
            gameday=self.gd_b, official=self.official
        )
        self.rows = {
            "gamedays.Gameday": (self.draft_a, self.draft_b),
            "passcheck.Player": (self.player_a, self.player_b),
            "passcheck.Playerlist": (self.roster_a, self.roster_b),
            "passcheck.PasscheckVerification": (
                self.verification_a,
                self.verification_b,
            ),
            "passcheck.PlayerlistTransfer": (self.transfer_a, self.transfer_b),
            "officials.OfficialGamedaySignup": (self.signup_a, self.signup_b),
        }
        assert set(self.rows) == set(VISIBILITY_MODELS)

    def make_draft(self, league, name, author):
        return Gameday.objects.create(
            name=name,
            season=self.season,
            league=league,
            date=self.today,
            start=datetime.time(10),
            author=author,
            status=Gameday.STATUS_DRAFT,
        )

    def make_template(self, league, name, owner):
        return ScheduleTemplate.objects.create(
            name=name,
            num_teams=4,
            num_fields=1,
            sharing=ScheduleTemplate.SHARING_PRIVATE,
            league=league,
            created_by=owner,
        )

    def actor(self, side):
        return self.la_a if side == "a" else self.la_b

    def league(self, side):
        return self.a if side == "a" else self.b

    def draft_row(self, side):
        return self.draft_a if side == "a" else self.draft_b

    def draft_game(self, side):
        return self.draft_game_a if side == "a" else self.draft_game_b

    def template_row(self, side):
        return self.template_a if side == "a" else self.template_b
