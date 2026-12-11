import datetime

from django.conf import settings
from rest_framework.exceptions import APIException
from django.db.models import Count, Q, Value, OuterRef, Exists, Subquery, IntegerField

from gamedays.api.serializers import GamedayInfoSerializer
from gamedays.models import Team, Gameinfo, Gameday, Gameresult
from gamedays.service.model_helper import GameresultHelper
from gamedays.service.team_permission import UserRequestPermission
from passcheck.api.serializers import (
    PasscheckGamesListSerializer,
    RosterSerializer,
    RosterValidationSerializer,
    PlayerAllGamedaysSerializer,
)
from passcheck.models import (
    Playerlist,
    PlayerlistGameday,
    TeamRelationship,
    PasscheckVerification,
    EmptyPasscheckVerification,
    EligibilityRule,
)
from passcheck.service.eligibility_validation import EligibilityValidator


class PasscheckException(Exception):
    pass


def _no_gate():
    return None


class PasscheckService:
    def __init__(self, user_permission=UserRequestPermission()):
        self.user_permission = user_permission

    def get_officiating_games(
        self, officials_team: Team, gameday, all_games_wanted=False
    ):
        return self._serialize_games(
            self._officiating_games_queryset(officials_team, gameday, all_games_wanted)
        )

    def _officiating_games_queryset(
        self, officials_team: Team, gameday, all_games_wanted=False
    ):
        """Today's rule: the account's team officiates (staff: every game)."""
        if officials_team is None and self.user_permission.is_staff:
            gameinfo = Gameinfo.objects.filter(gameday__in=gameday).order_by(
                "scheduled"
            )
        elif all_games_wanted:
            gameinfo = Gameinfo.objects.filter(gameday__in=gameday).order_by(
                "scheduled"
            )
            if not gameinfo.filter(officials=officials_team).exists():
                raise PasscheckException(
                    "Passcheck nicht erlaubt, da ihr als Team nicht am Spieltag spielt!"
                )
        else:
            gameinfo = Gameinfo.objects.filter(
                officials_id=officials_team, gameday__in=gameday
            ).order_by("scheduled")
            if not gameinfo.exists():
                raise PasscheckException(
                    "Ihr spielt heute nicht, deswegen gibt es keine Spiele für den Passcheck."
                )
            gameinfo = gameinfo.filter(scheduled__lte=gameinfo.first().scheduled)
        return gameinfo

    @staticmethod
    def _serialize_games(gameinfo):
        gameinfo = gameinfo.annotate(
            home_id=GameresultHelper.get_gameresult_team_subquery(
                is_home=True, team_column="id"
            ),
            home=GameresultHelper.get_gameresult_team_subquery(
                is_home=True, team_column="description"
            ),
            away_id=GameresultHelper.get_gameresult_team_subquery(
                is_home=False, team_column="id"
            ),
            away=GameresultHelper.get_gameresult_team_subquery(
                is_home=False, team_column="description"
            ),
        )
        gameinfo = gameinfo.annotate(
            is_checked_home=Exists(
                PasscheckVerification.objects.filter(
                    team=OuterRef("home_id"), gameday=OuterRef("gameday_id")
                )
            ),
            is_checked_away=Exists(
                PasscheckVerification.objects.filter(
                    team=OuterRef("away_id"), gameday=OuterRef("gameday_id")
                )
            ),
        )
        return PasscheckGamesListSerializer(
            gameinfo.values(*PasscheckGamesListSerializer.ALL_FIELD_VALUES), many=True
        ).data

    def get_passcheck_games(
        self, team_id, gameday_id=None, decide_game=None, legacy_gate=_no_gate
    ):
        """The games to check, for today's gamedays or one gameday.

        Without ``decide_game`` the account's team decides (today's rule).
        With it every game on those gamedays is one decision (R3-5, D35):
        ``decide_game(game, legacy)`` answers whether the caller may run the
        pass check on it, where ``legacy()`` is today's answer for that game.
        Where every answer is today's, the response is today's, errors included.
        ``legacy_gate()`` runs before today's rule is evaluated and may raise
        (the view's authentication check, so a refusal stays today's 401).
        """
        team = self._get_team(team_id)
        date = datetime.datetime.today()
        if settings.DEBUG:
            date = settings.DEBUG_DATE
        today_gamedays = Gameday.objects.filter(date=date)
        all_games_wanted = False
        if gameday_id is None:
            gameday = today_gamedays
        else:
            gameday = Gameday.objects.filter(id=gameday_id)
            all_games_wanted = True

        if decide_game is None:
            games = self.get_officiating_games(
                officials_team=team, gameday=gameday, all_games_wanted=all_games_wanted
            )
        else:
            legacy = _LegacyGames(
                lambda: self._officiating_games_queryset(
                    team, gameday, all_games_wanted
                ),
                legacy_gate,
            )
            games = self._serialize_games(
                self._decided_games(gameday, legacy, decide_game)
            )
        return {
            "officialsTeamName": team.description if team else team_id,
            "games": games,
            "gamedays": GamedayInfoSerializer(
                instance=today_gamedays.values("id", "name", "league__name"), many=True
            ).data,
        }

    @staticmethod
    def _decided_games(gameday, legacy, decide_game):
        """The games of ``gameday`` that ``decide_game`` allows, as a queryset.

        While no game is decided by the kernel (its league's area is not on),
        today's queryset itself, errors included; otherwise the allowed games,
        the kernel's answers where it decided and today's elsewhere.
        """
        candidates = list(
            Gameinfo.objects.filter(gameday__in=gameday)
            .select_related("gameday")
            .order_by("scheduled", "pk")
        )
        allowed, kernel = _decide_each(candidates, decide_game, legacy)
        if not kernel:
            # every answer was today's: today's list, or today's refusal
            return legacy.queryset()
        return Gameinfo.objects.filter(pk__in=[game.pk for game in allowed]).order_by(
            "scheduled", "pk"
        )

    def _get_team(self, team_id) -> Team:
        try:
            if type(team_id) is str:
                team = Team.objects.get(name=team_id)
            else:
                team = Team.objects.get(pk=team_id)
            return team
        except Team.DoesNotExist:
            return None

    def get_roster(self, team_id: int, year: int, gameday_id: int = None):
        team = self._get_team(team_id)
        if team is None:
            raise ValueError(f"Team {team_id} not found")
        years = (
            Playerlist.objects.filter(team=team)
            .exclude(gamedays__league__name=None)
            .values_list("gamedays__date__year", flat=True)
            .distinct()
        )
        all_leagues = (
            Playerlist.objects.filter(team=team, joined_on__year__lte=year)
            .filter(Q(left_on__isnull=True) | Q(left_on__year__gte=year))
            .filter(gamedays__date__year=year)
            .exclude(gamedays__league__name=None)
            .distinct()
            .values("gamedays__league", "gamedays__league__name")
        )
        league_annotations = {
            f'{league["gamedays__league"]}': Count(
                "gamedays__league",
                filter=(
                    Q(gamedays__league=league["gamedays__league"])
                    & Q(gamedays__date__year=year)
                ),
            )
            for league in all_leagues
        }
        roster = self._get_roster(team, gameday_id, league_annotations, year).values(
            *RosterSerializer.ALL_FIELD_VALUES, *list(league_annotations.keys())
        )
        team_data = TeamData(
            name=team.description,
            roster=RosterSerializer(
                instance=roster,
                is_staff=(self.user_permission.is_user_or_staff()),
                context={"all_leagues": list(all_leagues)},
                many=True,
            ).data,
            validator="",
        )
        return {
            "is_user_or_staff": self.user_permission.is_user_or_staff(),
            "all_leagues": list(all_leagues),
            "team": team_data,
            "team_id": team_id,
            "related_teams": list(
                team.relationship_additional_teams.all().values(
                    "team__description", "team__id"
                )
            ),
            "years": sorted(years, reverse=True),
        }

    def get_roster_with_validation(self, team_id: int, gameday_id: int):
        gameday: Gameday = Gameday.objects.get(pk=gameday_id)
        if not self.user_permission.is_staff:
            today = datetime.date.today()
            if settings.DEBUG:
                today = settings.DEBUG_DATE
            if today != gameday.date:
                raise PasscheckException(
                    f"Passcheck nicht erlaubt für Spieltag: {gameday_id}. Nur heutige Spieltage sind erlaubt."
                )
        roster = (
            self._get_roster(team_id, gameday_id, {})
            .filter(Q(joined_on__lte=gameday.date))
            .filter(Q(left_on__isnull=True) | Q(left_on__gt=gameday.date))
            .values(*RosterSerializer.ALL_FIELD_VALUES)
        )
        try:
            team = {
                "team": TeamData(
                    name=self._get_team(team_id).description,
                    roster=RosterSerializer(
                        instance=roster,
                        is_staff=self.user_permission.is_user_or_staff(),
                        many=True,
                    ).data,
                    validator=EligibilityValidator(
                        gameday.league, gameday
                    ).get_player_strength(),
                )
            }
        except EligibilityRule.DoesNotExist:
            raise LookupError(
                f'No EligibilityRule "{gameday.league}" for gameday "{gameday.name}" found'
            )
        try:
            passcheck_verification = PasscheckVerification.objects.get(
                team=team_id, gameday=gameday_id
            )
        except PasscheckVerification.DoesNotExist:
            passcheck_verification = EmptyPasscheckVerification()
        team["official_name"] = passcheck_verification.official_name
        team["note"] = passcheck_verification.note
        relationship = self._get_team_relationship(team_id)
        additional_teams_serialized = []
        for additional_team_link in relationship:
            try:
                additional_relation = additional_team_link.relationship_team
                if additional_relation.league == gameday.league:
                    continue
                gameday_league_annotation = {
                    f"{gameday.league_id}": Count(
                        "gamedays__league",
                        filter=(
                            Q(gamedays__league=gameday.league)
                            & Q(gamedays__date__year=gameday.date.year)
                            & ~Q(gamedays__id=gameday_id)
                        ),
                    )
                }
                roster_addiational_team = self._get_roster(
                    additional_relation.team.pk, gameday_id, gameday_league_annotation
                ).values(
                    *RosterSerializer.ALL_FIELD_VALUES,
                    *list(gameday_league_annotation.keys()),
                )
                if not roster_addiational_team.exists():
                    continue
                ev = EligibilityValidator(additional_relation.league, gameday)
                team_data = TeamData(
                    name=additional_relation.team.description,
                    roster=RosterValidationSerializer(
                        instance=roster_addiational_team,
                        is_staff=self.user_permission.is_user_or_staff(),
                        context={
                            "validator": ev,
                            "all_leagues": [{"gamedays__league": gameday.league_id}],
                        },
                        many=True,
                    ).data,
                    validator=ev.get_max_subs(),
                )
            except Team.relationship_team.RelatedObjectDoesNotExist:
                team_data = TeamData(
                    f"{additional_team_link.description} -> fehlt als Relationship Team",
                    [],
                    {},
                )
            except EligibilityRule.DoesNotExist:
                team_data = TeamData(
                    f"{additional_team_link.description} -> darf nicht in der Liga spielen",
                    [],
                    {},
                )
            additional_teams_serialized.append(team_data)
        team["additionalTeams"] = additional_teams_serialized
        return team

    def _get_team_relationship(self, team_id):
        try:
            relationship = TeamRelationship.objects.get(team=team_id)
            relationship = relationship.additional_teams.all()
        except TeamRelationship.DoesNotExist:
            relationship = []
        return relationship

    def _get_roster(self, team, gameday_id, league_annotations, year: int = None):
        if year is None:
            year = datetime.date.today().year
        is_selected_query = self._is_selected_query(gameday_id)
        gameday_jersey = self._get_gameday_jersey_query(gameday_id)

        return (
            Playerlist.objects.filter(team=team, joined_on__year__lte=year)
            .filter(Q(left_on__isnull=True) | Q(left_on__year__gte=year))
            .annotate(
                **league_annotations,
                is_selected=is_selected_query,
                gameday_jersey=gameday_jersey,
            )
        )

    def _is_selected_query(self, gameday_id):
        if gameday_id is None:
            is_selected_query = Value(False)
        else:
            is_selected_query = Exists(
                PlayerlistGameday.objects.filter(
                    playerlist=OuterRef("id"), gameday=gameday_id
                )
            )
        return is_selected_query

    def _get_gameday_jersey_query(self, gameday_id):
        return Subquery(
            PlayerlistGameday.objects.filter(
                playerlist=OuterRef("id"), gameday=gameday_id
            ).values("gameday_jersey")
        )

    def get_player_gamedays(self, player_id):
        player = Playerlist.objects.filter(id=player_id)
        all_gamedays = PlayerlistGameday.objects.filter(playerlist__in=player)
        all_leagues = all_gamedays.values_list(
            "gameday__league__name", flat=True
        ).distinct()
        all_years = all_gamedays.values_list(
            "gameday__date__year", flat=True
        ).distinct()
        all_gamedays = all_gamedays.order_by("gameday__league", "gameday__date")
        league_list = []
        for current_league in all_leagues:
            league_list.append(
                {
                    "league_name": current_league,
                    "gamedays": PlayerAllGamedaysSerializer(
                        instance=all_gamedays.filter(
                            gameday__league__name=current_league
                        ).values("gameday__date", "gameday__name", "id"),
                        many=True,
                    ).data,
                }
            )
        player_values = player.annotate(
            gameday_jersey=Value(None, output_field=IntegerField()),
            is_selected=Value(False),
        ).values(*RosterSerializer.ALL_FIELD_VALUES)
        team = player.first().team
        return {
            "years": all_years,
            "team": team.description,
            "team_id": team.id,
            "player": RosterSerializer(
                instance=player_values,
                is_staff=self.user_permission.is_user_or_staff(),
                many=True,
            ).data[0],
            "entries": league_list,
        }

    def get_passcheck_status(
        self, officials_team: str, decide_game=None, legacy_gate=_no_gate
    ):
        """Is the pass check of the caller's next games complete?

        Without ``decide_game``: today's rule (the account's team, its own
        verifications). With it (R3-5) every game of today's gamedays is one
        decision; while the kernel decides none of them (no league of today's
        games has the area on), the answer is today's. Otherwise completion
        counts per checked team of the allowed games, whoever submitted.
        """
        if decide_game is None:
            return self._legacy_status(officials_team)
        legacy = _LegacyGames(
            lambda: self._legacy_status_games(officials_team), legacy_gate
        )
        candidates = list(
            Gameinfo.objects.filter(gameday__date=self._today())
            .select_related("gameday")
            .order_by("scheduled", "pk")
        )
        allowed, kernel = _decide_each(candidates, decide_game, legacy)
        if not kernel:
            legacy_gate()
            return self._legacy_status(officials_team)
        return {"completed": self._all_checked(allowed)}

    @staticmethod
    def _today():
        if settings.DEBUG:
            return settings.DEBUG_DATE
        return datetime.datetime.today()

    def _legacy_status_games(self, officials_team: str):
        """The games today's status counts: the team's first games from today."""
        team = self._get_team(officials_team)
        if team is None:
            return Gameinfo.objects.none()
        gameinfo = Gameinfo.objects.filter(
            officials_id=team, gameday__date__gte=self._today()
        ).order_by("scheduled")
        first = gameinfo.first()
        if first is None:
            return gameinfo
        return gameinfo.filter(scheduled__lte=first.scheduled)

    def _legacy_status(self, officials_team: str):
        team = self._get_team(officials_team)
        if team is None:
            return {"completed": False}
        date = datetime.datetime.today()
        if settings.DEBUG:
            date = settings.DEBUG_DATE
        today_gamedays = Gameday.objects.filter(date__gte=date)
        gameinfo = Gameinfo.objects.filter(
            officials_id=team, gameday__in=today_gamedays
        ).order_by("scheduled")
        if not gameinfo.exists():
            return {"completed": False}
        games_to_check = gameinfo.filter(scheduled__lte=gameinfo.first().scheduled)
        number_of_teams_to_check = games_to_check.count() * 2
        verified_teams = PasscheckVerification.objects.filter(
            user__username=officials_team, gameday__in=today_gamedays
        )
        return {
            "completed": (
                True if number_of_teams_to_check == verified_teams.count() else False
            )
        }

    @staticmethod
    def _all_checked(games) -> bool:
        """Every team of the first games is checked, by whoever (D35)."""
        if not games:
            return False
        first = min(game.scheduled for game in games)
        to_check = [game for game in games if game.scheduled <= first]
        wanted = set(
            Gameresult.objects.filter(gameinfo__in=to_check).values_list(
                "team_id", "gameinfo__gameday_id"
            )
        )
        if not wanted:
            return False
        checked = set(
            PasscheckVerification.objects.filter(
                gameday__in={game.gameday_id for game in to_check},
                team__in={team for team, _ in wanted},
            ).values_list("team_id", "gameday_id")
        )
        return wanted <= checked


class _LegacyGames:
    """Today's list of games, computed at most once and only when asked.

    ``allows(pk)`` is the legacy answer for one game; a refusal of the whole
    list (a ``PasscheckException`` or an authentication error) is kept and
    answers every game with no.
    """

    def __init__(self, compute, gate=None):
        self._compute = compute
        self._gate = gate or _no_gate
        self.evaluated = False
        self.error = None
        self._queryset = None
        self.ids = frozenset()

    def _run(self):
        if self.evaluated:
            return
        self.evaluated = True
        try:
            self._gate()
            self._queryset = self._compute()
            self.ids = frozenset(self._queryset.values_list("pk", flat=True))
        except (PasscheckException, APIException) as error:
            # kept: it answers only where today's rule decides the response
            self.error = error

    def allows(self, pk) -> bool:
        self._run()
        return pk in self.ids

    def queryset(self):
        self._run()
        if self.error is not None:
            raise self.error
        return self._queryset


def _decide_each(candidates, decide_game, legacy):
    """``(allowed games, whether the kernel decided any of them)``.

    A game is kernel-decided when ``decide_game`` answered without asking
    today's rule (its league's area is on).
    """
    allowed, kernel = [], False
    for game in candidates:
        asked = []

        def today(game=game, asked=asked):
            asked.append(True)
            return legacy.allows(game.pk)

        if decide_game(game, today):
            allowed.append(game)
        kernel = kernel or not asked
    return allowed, kernel


class PasscheckServicePlayers:
    def create_roster_and_passcheck_verification(
        self, team_id, gameday_id, user, data, official_id=None
    ):
        """Write the gameday roster and the verification.

        ``user`` is the Django user as before; a Moodle-only referee passes no
        user (``None``) and its ``official_id`` instead (R3-5, D30).
        """
        all_relevant_team_ids = list(
            Team.objects.get(pk=team_id)
            .relationship_additional_teams.all()
            .values_list("team__id", flat=True)
        ) + [team_id]
        PlayerlistGameday.objects.filter(
            playerlist__team__in=all_relevant_team_ids, gameday=gameday_id
        ).delete()
        self._create_roster(gameday_id, data["roster"])
        self._create_passcheck_verification(
            gameday_id,
            team_id,
            user,
            data.get("official_name"),
            data.get("note"),
            official_id,
        )

    # noinspection PyMethodMayBeStatic
    def _create_roster(self, gameday_id, roster: []):
        for player in roster:
            player_id = player["id"]
            PlayerlistGameday.objects.update_or_create(
                playerlist_id=player_id,
                gameday_id=gameday_id,
                defaults={
                    "playerlist_id": player_id,
                    "gameday_id": gameday_id,
                    "gameday_jersey": player["jersey_number"],
                },
            )

    # noinspection PyMethodMayBeStatic
    def _create_passcheck_verification(
        self, gameday_id, team_id, user, official_name, note, official_id=None
    ):
        PasscheckVerification.objects.update_or_create(
            team_id=team_id,
            gameday_id=gameday_id,
            defaults={
                "official_name": official_name,
                "user": user,
                "official_id": official_id,
                "gameday_id": gameday_id,
                "team_id": team_id,
                "note": note,
            },
        )


class TeamData(dict):
    def __init__(self, name, roster, validator):
        roster = sorted(
            roster,
            key=lambda x: (x.get("jersey_number") is None, x.get("jersey_number", 100)),
        )
        super().__init__(name=name, roster=roster, validator=validator)
