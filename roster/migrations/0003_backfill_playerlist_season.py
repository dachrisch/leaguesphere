"""Backfill ``Playerlist.season`` from the ``joined_on`` year.

Phase R1 copied passcheck's rows, and passcheck has no ``season`` column, so
every copied row arrives with ``season = NULL``. Without this backfill the season
page (``/roster/team/<pk>/list/``) only shows the rows whose ``joined_on`` year
happens to match the season's slug — the "legacy NULL-season" fallback in
``RosterSeasonService`` — and an existing roster looks almost empty.

A row joins the season whose slug or name contains its ``joined_on`` year; a tie
between candidates goes to the greatest slug, because slug order is the only
season order this codebase has (``gamedays/service/season.py``). A row whose
year matches no season keeps ``NULL`` and stays on the fallback.

Reversible: the reverse clears the column back to ``NULL``.

The year is matched as a whole number, not as a substring, so a season called
"Saison 12026" does not capture the year 2026. Slug order is a *string*
comparison, which is why the tie-break is spelled out here instead of relying on
a database ``MAX``.
"""

import re

from django.db import migrations

# A four-digit year standing on its own: not part of a longer number.
YEAR = re.compile(r"(?<!\d)(\d{4})(?!\d)")


def _years_in(text) -> set:
    """The standalone four-digit numbers in ``text`` (empty for ``None``)."""
    return {int(match) for match in YEAR.findall(text or "")}


def season_by_year(rows) -> dict:
    """Map ``year -> season pk``; the greatest slug wins a tie.

    ``rows`` is an iterable of ``(slug, name, pk)``. Sorting by slug and letting
    later entries overwrite earlier ones gives every year the greatest slug
    that mentions it.
    """
    result = {}
    for slug, name, pk in sorted(rows, key=lambda row: (row[0] or "", row[2])):
        for year in _years_in(slug) | _years_in(name):
            result[year] = pk
    return result


def backfill_seasons(apps, schema_editor):
    """Assign every row the season its ``joined_on`` year names.

    One ``UPDATE`` per matched season (bounded by the number of seasons, not by
    the number of rows), so the migration stays cheap on production data.
    """
    Playerlist = apps.get_model("roster", "Playerlist")
    Season = apps.get_model("gamedays", "Season")

    by_year = season_by_year(Season.objects.values_list("slug", "name", "pk"))
    updates = {}
    for pk, joined_on in Playerlist.objects.filter(season__isnull=True).values_list(
        "pk", "joined_on"
    ):
        season_pk = by_year.get(joined_on.year)
        if season_pk is not None:
            updates.setdefault(season_pk, []).append(pk)
    for season_pk, pks in updates.items():
        Playerlist.objects.filter(pk__in=pks).update(season_id=season_pk)


def clear_seasons(apps, schema_editor):
    """The reverse: every row returns to the legacy ``NULL`` fallback."""
    Playerlist = apps.get_model("roster", "Playerlist")
    Playerlist.objects.update(season=None)


class Migration(migrations.Migration):

    dependencies = [
        ("roster", "0002_copy_from_passcheck"),
    ]

    operations = [
        migrations.RunPython(backfill_seasons, clear_seasons),
    ]
