import datetime

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Q
from django.utils.translation import gettext as _
from rest_framework.exceptions import APIException

from gamedays.api.serializers import GamedayInfoSerializer
from core import roster_port
from gamedays.models import Team, Gameinfo, Gameday, Gameresult
from gamedays.service.club_visibility import dummy_team_q
from gamedays.service.model_helper import GameresultHelper
from gamedays.service.team_name_history import find_team_by_short_name
from gamedays.service.team_permission import UserRequestPermission
from league_table.models import LeagueSeasonConfig
from passcheck.api.serializers import (
    PasscheckGamesListSerializer,
    RosterSerializer,
    RosterValidationSerializer,
    SidelineSerializer,
)
from passcheck.models import (
    TeamRelationship,
    PasscheckVerification,
    EmptyPasscheckVerification,
    EligibilityRule,
)
from passcheck.service.eligibility_validation import EligibilityValidator


class EligibilityNotConfigured(Exception):
    """The league has no usable eligibility rule: configuration, not a lookup."""

    def __init__(self, league_name):
        super().__init__(f"No single EligibilityRule for league {league_name!r}")
        self.league_name = league_name


class PasscheckException(Exception):
    pass


def _no_gate():
    return None


class PasscheckService:
    def __init__(self, user_permission=None):
        # A fresh permission per instance: a shared default let a caller's
        # is_staff/is_user mutation leak into every later PasscheckService()
        # (and skip the today-only date guard).
        if user_permission is None:
            user_permission = UserRequestPermission()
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
                raise PasscheckException(_("passcheck.games.team_not_playing"))
        else:
            gameinfo = Gameinfo.objects.filter(
                officials_id=officials_team, gameday__in=gameday
            ).order_by("scheduled")
            if not gameinfo.exists():
                raise PasscheckException(_("passcheck.games.no_games_today"))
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
            is_placeholder_home=Exists(
                Team.objects.filter(dummy_team_q(), pk=OuterRef("home_id"))
            ),
            is_placeholder_away=Exists(
                Team.objects.filter(dummy_team_q(), pk=OuterRef("away_id"))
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
                team = find_team_by_short_name(team_id)
                if team is None:
                    raise Team.DoesNotExist
            else:
                team = Team.objects.get(pk=team_id)
            return team
        except Team.DoesNotExist:
            return None

    def _active_bans(self, team_id, on_date, roster):
        """The active bans of the roster's players: player id -> message.

        One batched port call per team. A ban is roster data, so passcheck asks
        ``core.roster_port`` and never imports roster; a missing port
        registration raises instead of meaning "nobody is banned".
        """
        player_ids = [row["player__id"] for row in roster]
        if not player_ids:
            return {}
        return roster_port.active_bans(team_id, on_date, player_ids)

    def get_roster_with_validation(self, team_id: int, gameday_id: int):
        gameday: Gameday = Gameday.objects.get(pk=gameday_id)
        if not self.user_permission.is_staff:
            today = datetime.date.today()
            if settings.DEBUG:
                today = settings.DEBUG_DATE
            if today != gameday.date:
                raise PasscheckException(
                    _("passcheck.roster.not_today") % {"gameday_id": gameday_id}
                )
        roster = self._roster_rows(team_id, gameday_id, on_date=gameday.date)
        # A sideline entry (Trainer, Physio, ...) is not a player: it never
        # reaches the eligibility validator or the strength count.
        players = [row for row in roster if row.get("sideline_role") is None]
        sideline = [row for row in roster if row.get("sideline_role") is not None]
        try:
            # The validator first: its missing rule is a 404 and asks no ban.
            eligibility_validator = EligibilityValidator(gameday.league, gameday)
            bans = self._active_bans(team_id, gameday.date, roster)
            team_validator = eligibility_validator.get_player_strength()
            team_validator["max_foreigner_marker_players"] = (
                self._max_foreigner_marker_players(gameday)
            )
            roster_team = self._get_team(team_id)
            if roster_team is None:
                raise LookupError(f"No team {team_id} found")
            team = {
                "team": TeamData(
                    name=roster_team.description,
                    roster=RosterSerializer(
                        instance=players,
                        is_staff=self.user_permission.is_user_or_staff(),
                        context={"bans": bans},
                        many=True,
                    ).data,
                    validator=team_validator,
                )
            }
            team["team"]["sideline"] = SidelineSerializer(
                instance=sideline,
                is_staff=self.user_permission.is_user_or_staff(),
                context={"bans": bans},
                many=True,
            ).data
        except EligibilityRule.DoesNotExist:
            raise EligibilityNotConfigured(gameday.league.name)
        except EligibilityRule.MultipleObjectsReturned:
            # which of the two applies is the league's decision, not a guess
            raise EligibilityNotConfigured(gameday.league.name)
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
                roster_addiational_team = self._roster_rows(
                    additional_relation.team.pk,
                    gameday_id,
                    count_league_ids=(gameday.league_id,),
                    on_date=gameday.date,
                )
                if not roster_addiational_team:
                    continue
                additional_players = [
                    row
                    for row in roster_addiational_team
                    if row.get("sideline_role") is None
                ]
                additional_sideline = [
                    row
                    for row in roster_addiational_team
                    if row.get("sideline_role") is not None
                ]
                additional_bans = self._active_bans(
                    additional_relation.team.pk,
                    gameday.date,
                    roster_addiational_team,
                )
                ev = EligibilityValidator(additional_relation.league, gameday)
                team_data = TeamData(
                    name=additional_relation.team.description,
                    roster=RosterValidationSerializer(
                        instance=additional_players,
                        is_staff=self.user_permission.is_user_or_staff(),
                        context={
                            "validator": ev,
                            "all_leagues": [{"gamedays__league": gameday.league_id}],
                            "bans": additional_bans,
                        },
                        many=True,
                    ).data,
                    validator=ev.get_max_subs(),
                )
                team_data["sideline"] = SidelineSerializer(
                    instance=additional_sideline,
                    is_staff=self.user_permission.is_user_or_staff(),
                    context={"bans": additional_bans},
                    many=True,
                ).data
            except Team.relationship_team.RelatedObjectDoesNotExist:
                team_data = TeamData(
                    _("passcheck.relationship.missing_relationship_team")
                    % {"team": additional_team_link.description},
                    [],
                    {},
                )
            except EligibilityRule.DoesNotExist:
                team_data = TeamData(
                    _("passcheck.relationship.not_eligible_for_league")
                    % {"team": additional_team_link.description},
                    [],
                    {},
                )
            additional_teams_serialized.append(team_data)
        team["additionalTeams"] = additional_teams_serialized
        return team

    @staticmethod
    def _max_foreigner_marker_players(gameday) -> int:
        """The league/season A-player limit (default 3 when no config exists)."""
        configured = (
            LeagueSeasonConfig.objects.filter(
                league_id=gameday.league_id, season_id=gameday.season_id
            )
            .values_list("max_foreigner_marker_players", flat=True)
            .first()
        )
        return 3 if configured is None else configured

    def _get_team_relationship(self, team_id):
        try:
            relationship = TeamRelationship.objects.get(team=team_id)
            relationship = relationship.additional_teams.all()
        except TeamRelationship.DoesNotExist:
            relationship = []
        return relationship

    def _roster_rows(self, team_id, gameday_id, count_league_ids=(), on_date=None):
        """The roster for a gameday, through ``core.roster_port``.

        Roster owns the roster tables since Phase R2, so verification asks the
        port. Phase C removed passcheck's frozen tables and with them the logged
        fallback: an unregistered port now fails loud instead of serving a stale
        copy.
        """
        return roster_port.roster_for_gameday(
            team_id,
            gameday_id,
            count_league_ids=count_league_ids,
            on_date=on_date,
        )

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
        # a placeholder side ("Gewinner HF1") has nobody to check yet
        sides = games_to_check.aggregate(
            games=Count("pk", distinct=True),
            placeholders=Count(
                "gameresult", filter=dummy_team_q("gameresult__team__"), distinct=True
            ),
        )
        number_of_teams_to_check = sides["games"] * 2 - sides["placeholders"]
        if not number_of_teams_to_check:
            return {"completed": False}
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
        """Every team of the first games is checked, by whoever (D35).

        A placeholder side has nobody to check yet and is not waited for; once
        its team is known the answer covers that team too.
        """
        if not games:
            return False
        first = min(game.scheduled for game in games)
        to_check = [game for game in games if game.scheduled <= first]
        wanted = set(
            Gameresult.objects.filter(gameinfo__in=to_check)
            .exclude(dummy_team_q("team__"))
            .values_list("team_id", "gameinfo__gameday_id")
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
        # Keep the Team lookup (the missing-team refusal) and resolve related
        # teams in either direction so an SG loan clears the member clubs'
        # selections on this gameday too.
        Team.objects.get(pk=team_id)
        related = {int(team_id)}
        for main_id, additional_id in TeamRelationship.objects.filter(
            Q(team_id=team_id) | Q(additional_teams=team_id, team__is_sg=True)
        ).values_list("team_id", "additional_teams"):
            related.update((main_id, additional_id))
        related.discard(None)
        all_relevant_team_ids = sorted(related)

        # Participation rows are roster's: clear and re-create through the port.
        # Fail loud if it is unwired -- writing passcheck's frozen tables here
        # would silently diverge from the roster the UI now writes.
        #
        # A payload that carries ``sideline`` also replaces the sideline
        # presence, in one transaction with the selection: a refused write
        # (banned player or banned sideline) must not leave half of it.
        def write():
            roster_port.set_gameday_selection(
                all_relevant_team_ids, gameday_id, data["roster"], actor=user
            )
            if "sideline" in data:
                roster_port.set_sideline_presence(
                    [team_id], gameday_id, data.get("sideline") or []
                )

        if "sideline" in data:
            with transaction.atomic():
                write()
        else:
            write()
        self._create_passcheck_verification(
            gameday_id,
            team_id,
            user,
            data.get("official_name"),
            data.get("note"),
            official_id,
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
