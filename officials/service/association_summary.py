"""The numbers above the Landesverband list, counted from its serialized rows."""

from officials.service.official_service import LICENSE_LEVELS, license_rank


def summarize_association(rows, *, with_signups: bool) -> dict:
    """Totals over the listed officials, without a further query.

    Licence levels count currently valid licences only; the list also holds
    expired ones. ``signed_up`` needs the rows' ``courses`` and is ``None``
    for those who may not see them.
    """
    valid_ranks = [license_rank(row["license"]) for row in rows if row["is_valid"]]
    return {
        "valid": len(valid_ranks),
        "levels": [
            (level, valid_ranks.count(rank))
            for rank, level in enumerate(LICENSE_LEVELS)
        ],
        "teams": len({row["team_id"] for row in rows} - {None}),
        "wants_to_whistle": sum(1 for row in rows if row["wants_to_whistle"]),
        "signed_up": (
            sum(1 for row in rows if row["courses"]) if with_signups else None
        ),
    }
