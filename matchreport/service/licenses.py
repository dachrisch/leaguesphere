"""Licence lookup shared by the officials table and the match report sheets."""

from datetime import date, timedelta

from django.db.models import OuterRef, QuerySet, Subquery

from officials.models import OfficialLicenseHistory
from officials.service.license_validity import validity_lower_bound


def annotate_licenses(officials: QuerySet, on_date: date) -> QuerySet:
    """Adds ``latest_license`` and ``last_started_license_date`` to a
    ``GameOfficial`` queryset, as of ``on_date``."""
    # Correlated subquery so every official's license is resolved in the
    # same query as the officials table, instead of one query per
    # official (N+1). A license is valid on the gameday if the gameday
    # falls within the license validity period: training date (created_at)
    # to approximately one year later (created_at + 365 days), as defined
    # by OfficialLicenseHistory.valid_until() - validity_lower_bound()
    # shares this window with
    # officials/service/officials_compliance_service.py so the two can't
    # independently drift apart. When more than one license is valid at
    # once, the highest-ranked one wins (F1 over F2 over F3...) - never
    # whichever was issued more recently, so no date field is passed to
    # order_by_rank() here.
    latest_license = (
        OfficialLicenseHistory.objects.filter(
            official_id=OuterRef("official"),
            created_at__lte=on_date,
            created_at__gt=validity_lower_bound(on_date),
        )
        .order_by_rank()
        .values("license__name")[:1]
    )
    # When there's no currently valid license, this resolves the most
    # recently *started* one as of the gameday (regardless of whether
    # it's still valid) so the "Lizenz" cell can show when it expired,
    # instead of just going blank. Ordered by recency, not rank - this
    # is "what did they last hold", not "what's their best license".
    last_started_license_date = (
        OfficialLicenseHistory.objects.filter(
            official_id=OuterRef("official"),
            created_at__lte=on_date,
        )
        .order_by("-created_at")
        .values("created_at")[:1]
    )
    return officials.annotate(
        latest_license=Subquery(latest_license),
        last_started_license_date=Subquery(last_started_license_date),
    )


def expired_on(last_started: date | None) -> date | None:
    """The day a licence started on ``last_started`` ran out."""
    if last_started is None:
        return None
    return last_started + timedelta(days=365)
