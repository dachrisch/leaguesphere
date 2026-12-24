"""Every non-SG team belongs to a club.

The relationship migration (``passcheck.0014``) grouped linked teams into
clubs but left unassigned teams without one. Create a standalone club for each
remaining real team and link it. Teams whose location is the ``dummy``
placeholder all go to one shared ``dummy`` club. Then enforce the invariant in
the database. SG teams stay without a single club: they belong to their member
clubs through ``sg_clubs``.
"""

from django.db import migrations, models
import django.db.models.deletion
from django.utils.text import slugify


def _unique_name(Club, wanted, suffix):
    name = (wanted or "").strip() or f"Team {suffix}"
    if not Club.objects.filter(name=name).exists():
        return name
    candidate = f"{name} ({suffix})"
    counter = 2
    while Club.objects.filter(name=candidate).exists():
        candidate = f"{name} ({suffix}-{counter})"
        counter += 1
    return candidate


def _unique_slug(Club, name, suffix):
    base = slugify(name) or f"club-{suffix}"
    slug = base
    counter = 2
    while Club.objects.filter(slug=slug).exists():
        slug = f"{base}-{counter}"
        counter += 1
    return slug


def _is_dummy_location(location):
    return str(location or "").strip().casefold() == "dummy"


def _get_or_create_dummy_club(Club):
    dummy = (
        Club.objects.filter(name__iexact="dummy").order_by("pk").first()
        or Club.objects.filter(slug__iexact="dummy").order_by("pk").first()
    )
    if dummy is not None:
        return dummy
    slug = "dummy"
    counter = 2
    while Club.objects.filter(slug=slug).exists():
        slug = f"dummy-{counter}"
        counter += 1
    return Club.objects.create(name="dummy", slug=slug)


def assign_standalone_clubs(apps, schema_editor):
    Team = apps.get_model("gamedays", "Team")
    Club = apps.get_model("gamedays", "Club")
    dummy_club = None
    for team in Team.objects.filter(is_sg=False).order_by("pk"):
        if _is_dummy_location(team.location):
            if dummy_club is None:
                dummy_club = _get_or_create_dummy_club(Club)
            Team.objects.filter(pk=team.pk).update(club=dummy_club)
        elif team.club_id is None:
            name = _unique_name(Club, team.description, team.pk)
            club = Club.objects.create(
                name=name,
                slug=_unique_slug(Club, name, team.pk),
                association_id=team.association_id,
            )
            Team.objects.filter(pk=team.pk).update(club=club)


def clear_standalone_clubs(apps, schema_editor):
    Team = apps.get_model("gamedays", "Team")
    Club = apps.get_model("gamedays", "Club")
    dummy = (
        Club.objects.filter(name__iexact="dummy").order_by("pk").first()
        or Club.objects.filter(slug__iexact="dummy").order_by("pk").first()
    )
    if dummy is not None:
        Team.objects.filter(club=dummy, is_sg=False).update(club=None)
        if not Team.objects.filter(club=dummy).exists():
            Club.objects.filter(pk=dummy.pk).delete()
    standalone = []
    for club in Club.objects.all():
        teams = list(Team.objects.filter(club_id=club.pk).values_list("pk", "is_sg"))
        if len(teams) == 1 and not teams[0][1]:
            standalone.append((club.pk, teams[0][0]))
    for club_id, team_id in standalone:
        Team.objects.filter(pk=team_id).update(club=None)
        Club.objects.filter(pk=club_id).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("gamedays", "0065_club_contact_social_fields"),
        ("gamedays", "0065_venue_map"),
        ("passcheck", "0014_club_membership_from_relationships"),
    ]

    operations = [
        migrations.RunPython(assign_standalone_clubs, clear_standalone_clubs),
        migrations.AlterField(
            model_name="team",
            name="club",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="teams",
                to="gamedays.club",
            ),
        ),
        migrations.AddConstraint(
            model_name="team",
            constraint=models.CheckConstraint(
                condition=models.Q(is_sg=True) | models.Q(club__isnull=False),
                name="gamedays_team_nonsg_has_club",
            ),
        ),
    ]
