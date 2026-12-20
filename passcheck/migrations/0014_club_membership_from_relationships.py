"""Turn the existing TeamRelationship Verein groups into Club memberships.

``TeamRelationship`` was the only Verein concept: a team row plus its
``additional_teams`` M2M. Every connected group becomes one ``gamedays.Club``
and every team in it gets ``Team.club``, so ``core.roster_port.club_groups``
can keep answering the same groups from the club membership. Teams without a
relationship stay unassigned -- they are their own group, exactly as before.

The relationship rows are untouched: ``lower_teams`` and the league-specific
eligibility data stay where they are. The club name is a rollout default
(the shared prefix of the group's team descriptions, else the description of
the smallest team id) and is meant to be curated in the club management UI.
"""

from django.db import migrations
from django.utils.text import slugify


def _shared_prefix(names):
    """Longest common leading words of ``names`` (never a partial word).

    Team descriptions end in a category ("Same Club U13" / "Same Club U15");
    a character prefix would stop at "Same Club U1", a word prefix at the
    useful "Same Club".
    """
    if not names:
        return ""
    tokens = [name.split() for name in names]
    common = []
    for column in zip(*tokens):
        if len(set(column)) != 1:
            break
        common.append(column[0])
    return " ".join(common)


def _unique_club_name(Club, wanted, fallback, suffix):
    name = wanted if len(wanted) >= 3 else fallback
    if not Club.objects.filter(name=name).exists():
        return name
    name = f"{name} ({suffix})"
    counter = 2
    while Club.objects.filter(name=name).exists():
        name = f"{wanted if len(wanted) >= 3 else fallback} ({suffix}-{counter})"
        counter += 1
    return name


def _unique_slug(Club, name, suffix):
    base = slugify(name) or f"club-{suffix}"
    slug = base
    counter = 2
    while Club.objects.filter(slug=slug).exists():
        slug = f"{base}-{counter}"
        counter += 1
    return slug


def club_membership_from_relationships(apps, schema_editor):
    Team = apps.get_model("gamedays", "Team")
    Club = apps.get_model("gamedays", "Club")
    TeamRelationship = apps.get_model("passcheck", "TeamRelationship")

    parent = {}

    def find(team_id):
        root = team_id
        while parent[root] != root:
            root = parent[root]
        while parent[team_id] != root:
            parent[team_id], team_id = root, parent[team_id]
        return root

    def union(left, right):
        for team_id in (left, right):
            parent.setdefault(team_id, team_id)
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            low, high = sorted((left_root, right_root))
            parent[high] = low

    rows = TeamRelationship.objects.values_list("team_id", "additional_teams__id")
    for team_id, partner_id in rows:
        parent.setdefault(team_id, team_id)
        if partner_id is not None:
            union(team_id, partner_id)

    groups = {}
    for team_id in parent:
        groups.setdefault(find(team_id), []).append(team_id)

    descriptions = dict(Team.objects.values_list("id", "description"))
    for _root, team_ids in sorted(groups.items()):
        # A relationship without partners is a group of one: no club identity
        # is invented for it, and it stays its own group as before.
        if len(team_ids) < 2:
            continue
        smallest = min(team_ids)
        wanted = _shared_prefix([descriptions[team_id] for team_id in sorted(team_ids)])
        name = _unique_club_name(Club, wanted, descriptions[smallest], suffix=smallest)
        club = Club.objects.create(name=name, slug=_unique_slug(Club, name, smallest))
        Team.objects.filter(pk__in=team_ids).update(club=club)


def clear_club_membership(apps, schema_editor):
    Team = apps.get_model("gamedays", "Team")
    Club = apps.get_model("gamedays", "Club")
    Team.objects.filter(club__isnull=False).update(club=None)
    Club.objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ("gamedays", "0057_club_identity"),
        ("passcheck", "0013_alter_eligibilityrule_options_and_more"),
    ]

    operations = [
        migrations.RunPython(club_membership_from_relationships, clear_club_membership),
    ]
