"""``LeagueRollout``: the per-league, per-area switch (D33, R68).

``mode`` is *off* (legacy decides), *shadow* (legacy decides, the kernel is
compared and logged) or *on* (the kernel decides). A missing row means *off*.
``scope_key`` (``sys`` / ``league:<id>``) is a derived non-null column, bound to
``league`` by a CHECK (the same ``Exact``/``Concat`` as ``Grant``). The row's real
key is ``(league, area)``. MariaDB and MySQL allow duplicate NULLs in a unique index
and ignore ``UniqueConstraint(condition=...)``, so the platform rows (``league``
NULL) are held unique by ``(scope_key, area)``, the key the lookups use.
"""

from django.conf import settings
from django.db import models
from django.db.models import CharField, Q, Value
from django.db.models.functions import Cast, Concat
from django.db.models.lookups import Exact

from access import actions as catalogue
from core.authz import MODES, OFF


class LeagueRollout(models.Model):
    league = models.ForeignKey(
        "gamedays.League", null=True, blank=True, on_delete=models.CASCADE
    )
    area = models.CharField(max_length=32, choices=[(a, a) for a in catalogue.AREAS])
    mode = models.CharField(max_length=6, choices=[(m, m) for m in MODES], default=OFF)
    scope_key = models.CharField(max_length=32, editable=False)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["league", "area"], name="access_rollout_league_area_unique"
            ),
            models.UniqueConstraint(
                fields=["scope_key", "area"], name="access_rollout_unique"
            ),
            models.CheckConstraint(
                condition=Q(mode__in=list(MODES)), name="access_rollout_mode"
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        league__isnull=True,
                        scope_key="sys",
                        area__in=list(catalogue.PLATFORM_AREAS),
                    )
                    | Q(
                        Exact(
                            Cast("scope_key", CharField()),
                            Concat(Value("league:"), Cast("league_id", CharField())),
                        ),
                        league__isnull=False,
                        area__in=list(catalogue.LEAGUE_AREAS),
                    )
                ),
                name="access_rollout_scope_shape",
            ),
        ]

    def save(self, *args, **kwargs):
        self.scope_key = catalogue.scope_key_of(self.league_id, None)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.scope_key} {self.area}: {self.mode}"
