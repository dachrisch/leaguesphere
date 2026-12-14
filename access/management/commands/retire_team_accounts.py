"""Retire a league's shared team accounts (R4-4, D21, pre-checks E1-E3).

python manage.py retire_team_accounts --league <slug> [--dry-run]
python manage.py retire_team_accounts --league <slug> --reactivate [--team <name|id>] [--dry-run]

Retiring sets ``is_active = False`` on the league's shared team accounts (D42:
a user named like one of its teams or holding ``TEAM_ACCOUNT`` on it): a
retired account cannot log in any more. The league's ``team-accounts``
rollout area records the retirement (*on*); it needs the league's ``scoring``,
``rosters`` and the platform ``misc`` area *on* first (E3), because the legacy
code there still identifies a team by its account's username.

It refuses while a team of the league has no accepted personal
``TEAM_MANAGER``, or while a team that officiates games has no accepted person
holding ``game.score`` for it (E1; ``--dry-run`` lists exactly what would block
it and writes nothing). "Accepted" means the person holds the grant: an
invitation creates it on accept, and a reviewed seed grants it directly.

A shared account that is a team account of another league too refuses the run
(``--allow-cross-league`` overrides): one password serves both leagues, and the
other league cannot reactivate it while its own ``team-accounts`` area is off.

``--reactivate`` sets the accounts back to active and the area back to *off*
(the rollback order: reactivate first, then the areas it pins). With
``--team`` it reverses one team's account only and leaves the area on: the
match-day fallback when a team needs its shared account again.
"""

from collections import defaultdict
from functools import reduce
from operator import or_

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q

from access.models import Grant, LeagueRollout
from access.models.grant import shared_account_ids
from access.service.roles import teams_of
from access.service.rollout import (
    PINNED_LEAGUE_AREAS,
    PINNED_PLATFORM_AREAS,
    RolloutError,
    apply_rollout,
    seed_rows,
)
from core.authz import OFF, ON
from gamedays.models import Gameinfo, League, SeasonLeagueTeam, Team
from gamedays.service.season import current_season

AREA = "team-accounts"
# presets that carry game.score on a team (D18): a shared account never counts
SCORING_PRESETS = ("TEAM_MANAGER", "SCOREKEEPER")


def area_blockers(league) -> list:
    """E3: the league's ``scoring``/``rosters`` and the platform ``misc`` are on."""
    modes = {
        (scope, area): mode
        for scope, area, mode in LeagueRollout.objects.filter(
            Q(league=league) | Q(league__isnull=True)
        ).values_list("scope_key", "area", "mode")
    }
    blockers = [
        f"E3: league area {area} is not on"
        for area in PINNED_LEAGUE_AREAS
        if modes.get((f"league:{league.pk}", area), OFF) != ON
    ]
    blockers += [
        f"E3: platform area {area} is not on"
        for area in PINNED_PLATFORM_AREAS
        if modes.get(("sys", area), OFF) != ON
    ]
    return blockers


def team_accounts(teams):
    """The shared team accounts of ``teams`` (D42), as a queryset.

    A user named like one of the teams (case ignored, as everywhere) or holding
    ``TEAM_ACCOUNT`` on it. Association accounts are not team accounts: their
    name is an association's abbreviation.
    """
    named = reduce(or_, (Q(username__iexact=t.name) for t in teams), Q(pk__in=[]))
    return (
        get_user_model()
        .objects.filter(
            named | Q(grants__preset="TEAM_ACCOUNT", grants__team__in=teams)
        )
        .distinct()
    )


def readiness_blockers(league, teams) -> list:
    """E1: a personal TM per team, a personal scorer per officiating team.

    Personal means not a shared account (D42); inactive accounts admit nobody.
    A team that officiates a game of the league's current season needs a
    scorer, also when it plays in another league: the game is still scored at
    that gameday.
    """
    managers = set(
        Grant.objects.filter(
            team_id__in=[t.pk for t in teams],
            preset="TEAM_MANAGER",
            user__is_active=True,
        ).values_list("team_id", "user_id")
    )
    officiating = set(
        Gameinfo.objects.filter(
            gameday__league=league,
            gameday__season=current_season(league),
            officials__isnull=False,
        ).values_list("officials_id", flat=True)
    )
    scorers = set(
        Grant.objects.filter(team_id__in=officiating, user__is_active=True)
        .filter(Q(preset__in=SCORING_PRESETS) | Q(action="game.score"))
        .values_list("team_id", "user_id")
    )
    shared = shared_account_ids({user for _, user in managers | scorers})
    managed = {team for team, user in managers if user not in shared}
    scored = {team for team, user in scorers if user not in shared}
    names = dict(Team.objects.filter(pk__in=officiating).values_list("pk", "name"))
    blockers = [
        f"E1: team {t.name} has no accepted personal TEAM_MANAGER"
        for t in teams
        if t.pk not in managed
    ]
    blockers += [
        f"E1: team {names[pk]} officiates games and has no accepted person "
        "holding game.score"
        for pk in sorted(officiating, key=lambda pk: names[pk])
        if pk not in scored
    ]
    return blockers


def blockers(league, teams) -> list:
    return area_blockers(league) + readiness_blockers(league, teams)


def current_leagues(team_ids) -> dict:
    """Each team's current leagues (D32): the leagues of the newest season it
    appears in. One query, the rule of ``access.service.roles.teams_of``."""
    newest, seasons = {}, defaultdict(set)
    for team_id, slug, league_id in SeasonLeagueTeam.teams.through.objects.filter(
        team_id__in=team_ids
    ).values_list(
        "team_id", "seasonleagueteam__season__slug", "seasonleagueteam__league_id"
    ):
        newest[team_id] = max(newest.get(team_id, slug), slug)
        seasons[(team_id, slug)].add(league_id)
    return {team_id: seasons[(team_id, slug)] for team_id, slug in newest.items()}


def cross_league_accounts(league, accounts) -> list:
    """The selected accounts that are team accounts outside ``league`` too (D42).

    A shared account is one password for every team it belongs to: retiring it
    for one league cuts the other off, and the other league's ``--reactivate``
    cannot restore it while its own ``team-accounts`` area is off. Both shapes
    of a team account count (D42/B6): a ``TEAM_ACCOUNT`` grant on a team, and a
    username equal to a team's name. Returns ``(account, other league slugs)``
    per account, by username.
    """
    teams_of_user = defaultdict(set)
    for user_id, team_id in Grant.objects.filter(
        user__in=accounts, preset="TEAM_ACCOUNT", team__isnull=False
    ).values_list("user_id", "team_id"):
        teams_of_user[user_id].add(team_id)
    named = defaultdict(set)
    for team_id, name in Team.objects.filter(
        reduce(
            or_,
            (Q(name__iexact=account.username) for account in accounts),
            Q(pk__in=[]),
        )
    ).values_list("pk", "name"):
        named[name.casefold()].add(team_id)
    for account in accounts:
        teams_of_user[account.pk].update(named.get(account.username.casefold(), ()))
    leagues = current_leagues(
        {team for teams in teams_of_user.values() for team in teams}
    )
    others = {}
    for user_id, team_ids in teams_of_user.items():
        found = set().union(*(leagues.get(team, set()) for team in team_ids))
        found.discard(league.pk)
        if found:
            others[user_id] = found
    if not others:
        return []
    slugs = dict(
        League.objects.filter(pk__in=set().union(*others.values())).values_list(
            "pk", "slug"
        )
    )
    return [
        (account, sorted(slugs[pk] for pk in others[account.pk]))
        for account in accounts
        if account.pk in others
    ]


class Command(BaseCommand):
    help = (
        "Retire a league's shared team accounts (R4-4, D21); --reactivate "
        "reverses it, for one team with --team.\n"
        "A shared team account is a user named like one of the league's teams "
        "- a personal user whose username equals a team name is one too "
        "(D42/B6) - or holding TEAM_ACCOUNT on one. Retiring needs a personal "
        "TEAM_MANAGER per team, a personal game.score holder per officiating "
        "team (only this league's current season is checked: a team of this "
        "league officiating in another league is not), and the league's "
        "scoring and rosters plus the platform misc area on."
    )

    def add_arguments(self, parser):
        parser.add_argument("--league", required=True, help="the league's slug")
        parser.add_argument(
            "--reactivate",
            action="store_true",
            help="reverse the retirement: accounts active, area off",
        )
        parser.add_argument(
            "--team",
            help="with --reactivate: one team only (name or id), area stays on",
        )
        parser.add_argument(
            "--dry-run", action="store_true", help="list, write nothing"
        )
        parser.add_argument(
            "--allow-cross-league",
            action="store_true",
            help="retire a shared account that is a team account of another "
            "league too; without it such an account refuses the run, because "
            "the other league loses its login and cannot reactivate it while "
            "its own team-accounts area is off",
        )

    def handle(
        self,
        *args,
        league,
        reactivate=False,
        team=None,
        dry_run=False,
        allow_cross_league=False,
        **opts,
    ):
        target = League.objects.filter(slug=league).first()
        if target is None:
            raise CommandError(f"no league {league!r}")
        if team is not None and not reactivate:
            raise CommandError(
                "--team reverses one team's account: use it with --reactivate"
            )
        if reactivate:
            self._reactivate(target, team, dry_run)
        else:
            self._retire(target, dry_run, allow_cross_league)

    def _retire(self, league, dry_run, allow_cross_league):
        teams = teams_of(league)
        accounts = list(team_accounts(teams).order_by("username"))
        blocked = blockers(league, teams)
        active = [account for account in accounts if account.is_active]
        cross = cross_league_accounts(league, active)
        cross_slugs = {account.pk: slugs for account, slugs in cross}
        if dry_run:
            for account in active:
                marker = (
                    f" [cross-league: also in league "
                    f"{', '.join(cross_slugs[account.pk])}]"
                    if account.pk in cross_slugs
                    else ""
                )
                self.stdout.write(
                    f"would retire team account {account.username} "
                    f"(id {account.pk}){marker}"
                )
            for line in blocked:
                self.stdout.write(f"blocked: {line}")
            self.stdout.write(
                f"league {league.slug}: would retire {len(active)} team account(s) "
                "(dry run, nothing written)"
            )
            return
        problems = []
        if cross and not allow_cross_league:
            problems += [
                f"cross-league account {account.username} (id {account.pk}): "
                f"also in league {', '.join(slugs)}"
                for account, slugs in cross
            ]
            problems.append(
                "pass --allow-cross-league to retire a cross-league account anyway"
            )
        problems += blocked
        if problems:
            listing = "\n".join(f"  {line}" for line in problems)
            raise CommandError(f"league {league.slug}: refused\n{listing}")
        with transaction.atomic():
            if active:
                get_user_model().objects.filter(
                    pk__in=[account.pk for account in active]
                ).update(is_active=False)
            seed_rows(league)
            row = LeagueRollout.objects.get(league=league, area=AREA)
            try:
                apply_rollout([row], ON)
            except RolloutError as error:  # the rollout rule judges it again
                raise CommandError(str(error)) from error
        for account in active:
            self.stdout.write(
                f"retired team account {account.username} (id {account.pk}): "
                "it cannot log in any more"
            )
        self.stdout.write(
            f"league {league.slug}: {len(active)} team account(s) retired; "
            f"area {AREA} is on"
        )

    def _reactivate(self, league, team, dry_run):
        row = LeagueRollout.objects.filter(league=league, area=AREA).first()
        if row is None or row.mode != ON:
            raise CommandError(
                f"league {league.slug}: team-accounts is not on, nothing was retired"
            )
        teams = teams_of(league)
        if team is not None:
            wanted = [t for t in teams if t.name.casefold() == team.casefold()]
            wanted = wanted or [t for t in teams if str(t.pk) == team]
            if len(wanted) != 1:
                raise CommandError(f"league {league.slug} has no team {team!r}")
            teams = wanted
        accounts = list(team_accounts(teams).order_by("username"))
        inactive = [account for account in accounts if not account.is_active]
        if dry_run:
            for account in inactive:
                self.stdout.write(
                    f"would reactivate team account {account.username} "
                    f"(id {account.pk})"
                )
            self.stdout.write(
                f"league {league.slug}: would reactivate {len(inactive)} "
                "team account(s) (dry run, nothing written)"
            )
            return
        with transaction.atomic():
            if inactive:
                get_user_model().objects.filter(
                    pk__in=[account.pk for account in inactive]
                ).update(is_active=True)
            if team is None:
                try:
                    apply_rollout([row], OFF)
                except RolloutError as error:  # the rollout rule judges it again
                    raise CommandError(str(error)) from error
        for account in inactive:
            self.stdout.write(
                f"reactivated team account {account.username} (id {account.pk})"
            )
        if team is None:
            self.stdout.write(
                f"league {league.slug}: {len(inactive)} team account(s) "
                f"reactivated; area {AREA} is off"
            )
        else:
            self.stdout.write(
                f"league {league.slug}: {len(inactive)} team account(s) "
                f"reactivated for team {teams[0].name}; area {AREA} stays on"
            )
