from django.contrib.auth.models import User
from django.db import models
from django.db.models import QuerySet, Q
from django.utils.translation import gettext_lazy as _

from gamedays.models import Gameday, Team, League
from gamedays.service.roster_visibility import visible_team_ids


def partners_outside_club(team, partner_ids):
    """Partner team ids that are not in ``team``'s club (one query).

    Club membership is the Verein source of truth, so a relationship may only
    name partner teams of the same club. A team without a club has nothing to
    validate against: the rollout keeps it unassigned until its club is
    curated.

    An SG team has no single club: its lawful partners are teams of any
    member club (the borrowing loan flow). SG membership never makes the
    member clubs one Verein.
    """
    if team.is_sg:
        return list(
            Team.objects.filter(pk__in=partner_ids)
            .exclude(club__sg_teams=team)
            .values_list("pk", flat=True)
        )
    if team.club_id is None:
        return []
    return list(
        Team.objects.filter(pk__in=partner_ids)
        .exclude(club_id=team.club_id)
        .values_list("pk", flat=True)
    )


class EmptyPasscheckVerification:
    official_name = ""
    note = ""


class PasscheckVerificationQuerySet(models.QuerySet):
    def visible_to(self, actor):
        """The verifications of a visible team (R5-2)."""
        ids = visible_team_ids(actor)
        return self if ids is None else self.filter(team_id__in=ids)


class PasscheckVerification(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    # A Django user submits as ``user``, as before; a Moodle-only referee (an
    # official actor without a user, D16/D30) as ``official`` (R3-5).
    user = models.ForeignKey(
        User, on_delete=models.SET_DEFAULT, default=1, null=True, blank=True
    )
    official = models.ForeignKey(
        "officials.Official",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    official_name = models.CharField(max_length=100)
    team = models.ForeignKey(Team, on_delete=models.CASCADE)
    gameday = models.ForeignKey(Gameday, on_delete=models.CASCADE)
    note = models.TextField(default=None, blank=True, null=True)

    objects: QuerySet = PasscheckVerificationQuerySet.as_manager()

    def __str__(self):
        # an official-only verification (R3-5) has no user: name the official
        submitter = self.user if self.user_id is not None else self.official
        return f"{self.gameday} # {self.team.description} - {self.official_name} ({submitter})"


class TeamRelationship(models.Model):
    team = models.OneToOneField(
        Team, related_name="relationship_team", on_delete=models.CASCADE
    )
    league = models.ForeignKey(League, on_delete=models.CASCADE)
    additional_teams = models.ManyToManyField(
        Team, related_name="relationship_additional_teams"
    )
    # Explicit lower-team direction within the Verein: a subset of the row's
    # direct additional_teams (the only partners whose rows move on the sheet).
    lower_teams = models.ManyToManyField(
        Team, related_name="relationship_lower_teams", blank=True
    )

    objects: QuerySet = models.Manager()

    def __str__(self):
        return f"{self.team} # {self.league.name} - {[team.name for team in self.additional_teams.all()]}"

    class Meta:
        verbose_name = _("Team-Beziehung")
        verbose_name_plural = _("Team-Beziehungen")


class EligibilityRule(models.Model):
    league = models.ForeignKey(
        League, related_name="eligibility_for", on_delete=models.CASCADE
    )
    eligible_in = models.ManyToManyField(League, related_name="eligible_in")
    max_gamedays = models.IntegerField()
    max_subs_in_other_leagues = models.IntegerField(null=True, default=None, blank=True)
    minimum_player_strength = models.IntegerField()
    maximum_player_strength = models.IntegerField(null=True, default=None, blank=True)
    is_relegation_allowed = models.BooleanField(default=False)
    min_gamedays_for_final = models.IntegerField(default=2)
    ignore_player_age_until = models.IntegerField(default=19)
    except_for_women = models.BooleanField(default=True)

    objects: QuerySet = models.Manager()

    class Meta:
        verbose_name = _("Spielberechtigung")
        verbose_name_plural = _("Spielberechtigungen")
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(maximum_player_strength=-1)
                    | models.Q(
                        maximum_player_strength__gte=models.F("minimum_player_strength")
                    )
                ),
                name="maximum_player_strength_must_be_greater_equal_minimum",
            ),
        ]

    def __str__(self):
        emoji = "⬆️" if self.is_relegation_allowed else "⛔"
        return f"{self.league} -> {[league.name for league in self.eligible_in.all()]} {emoji}"
