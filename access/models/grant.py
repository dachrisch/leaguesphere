"""``Grant``: a preset or one single action, in a scope (D11, D17).

Scope shapes: ``sys`` (league, club, team and association null),
``league:<id>``, ``club:<id>``, ``team:<id>`` and ``association:<id>``.
``scope_key`` and ``grant_key`` are non-null columns derived in ``save()`` (and
in ``bulk_create``/``update``) because MariaDB permits duplicate NULLs in a
unique index, so ``UniqueConstraint(user, grant_key, scope_key)`` over the
nullable columns would not hold.

Every way a grant row appears or disappears writes a ``RoleAudit`` row: ``save()``,
``bulk_create``, an identity ``update()``, ``revoke()`` and a cascade from a
deleted user (a ``post_delete`` signal). ``Grant.objects.grant()``
and ``revoke()`` are the write API that also apply the delegation rule (R66).
``queryset.delete()`` and ``Grant.delete()`` are refused.
"""

from contextvars import ContextVar

from django.conf import settings
from django.db import IntegrityError, models, transaction
from django.db.models import CharField, Q, Value
from django.db.models.functions import Cast, Concat
from django.db.models.lookups import Exact
from django.db.models.signals import post_delete

from access import actions as catalogue
from access.models.audit import RoleAudit

IDENTITY_FIELDS = frozenset(
    {
        "user",
        "user_id",
        "preset",
        "action",
        "league",
        "club",
        "team",
        "association",
        "league_id",
        "club_id",
        "team_id",
        "association_id",
        "scope_key",
        "grant_key",
    }
)
# Who is revoking, so the post_delete audit row names them; unset for a cascade.
_REVOKER: ContextVar = ContextVar("access_revoker", default=None)
_REVOKING: ContextVar = ContextVar("access_revoking", default=False)


def _audit(rows, change, actor=None):
    """Append one ``RoleAudit`` row per grant, with the source ``grant()`` set."""
    RoleAudit.objects.bulk_create(
        [
            RoleAudit(
                actor=actor,
                subject_id=row.user_id,
                subject_label=f"user:{row.user_id}",
                preset_or_action=row.preset or row.action,
                scope_key=row.scope_key,
                change=change,
                source=(
                    getattr(row, "_audit_source", "")
                    if change == RoleAudit.GRANT
                    else ""
                ),
            )
            for row in rows
        ]
    )


class GrantError(ValueError):
    """An invalid grant shape or a refused write."""


def derive_and_validate(grant: "Grant") -> None:
    """Fill ``scope_key``/``grant_key`` and refuse an invalid combination."""
    has_preset, has_action = bool(grant.preset), bool(grant.action)
    if has_preset == has_action:
        raise GrantError("exactly one of preset and action must be set")
    scopes = [
        x is not None
        for x in (
            grant.league_id,
            grant.team_id,
            grant.club_id,
            grant.association_id,
        )
    ]
    if sum(scopes) > 1:
        raise GrantError(
            "a grant has a league, club, team or association scope, not several"
        )
    scope = catalogue.scope_type_of(
        grant.league_id, grant.team_id, grant.club_id, grant.association_id
    )
    if has_preset:
        preset = catalogue.PRESETS.get(grant.preset)
        if preset is None:
            raise GrantError(f"unknown preset {grant.preset!r}")
        if preset.scope != scope:
            raise GrantError(f"preset {grant.preset} needs a {preset.scope} scope")
        grant.grant_key = f"preset:{grant.preset}"
    else:
        action = catalogue.ACTIONS.get(grant.action)
        if action is None or action.public_read:
            raise GrantError(f"{grant.action!r} is not a grantable action")
        if scope not in action.scopes:
            raise GrantError(f"action {grant.action} cannot be held in a {scope} scope")
        grant.grant_key = f"action:{grant.action}"
    grant.scope_key = catalogue.scope_key_of(
        grant.league_id, grant.team_id, grant.club_id, grant.association_id
    )


AUDIT_FIELDS = (
    "user_id",
    "preset",
    "action",
    "scope_key",
    "grant_key",
    "association_id",
)

PEOPLE = "people.manage"


def shared_account_ids(user_ids) -> set:
    """Users among ``user_ids`` whose account is shared (D42): a team account
    (username = a team's name, or holding ``TEAM_ACCOUNT``) or an association
    account (username = an association's abbreviation). One query."""
    # an empty set asks nothing: Django answers ``pk__in=[]`` without a query
    return set(_shared_users(set(user_ids)).values_list("pk", flat=True))


def refuse_shared_people_manage(rows) -> None:
    """D42 on every write path: a shared account never holds ``people.manage``
    (anyone with its password could hand out roles).

    Called after the write, inside its transaction, so the state it judges is
    the combined one: a ``TEAM_ACCOUNT`` and a ``people.manage`` grant written
    together (one ``bulk_create``, a two-row ``update``) are refused like
    either written after the other; the transaction rolls back. One query, and
    none unless a row carries ``people.manage`` or is a ``TEAM_ACCOUNT``.
    """
    from django.db.models import Exists, OuterRef

    touched = {
        r.user_id
        for r in rows
        if r.preset == "TEAM_ACCOUNT"
        or PEOPLE in catalogue.actions_of(r.preset, r.action)
    }
    if not touched:
        return
    manages = Exists(
        Grant.objects.filter(user=OuterRef("pk")).filter(
            models.Q(preset__in=catalogue.PRESETS_WITH_PEOPLE) | models.Q(action=PEOPLE)
        )
    )
    if _shared_users(touched).filter(manages).exists():
        raise GrantError(
            "a shared team or association account never holds people.manage (D42)"
        )


def _shared_users(user_ids):
    """The users among ``user_ids`` whose account is shared (see
    ``shared_account_ids``), as a queryset."""
    from django.contrib.auth import get_user_model
    from django.db.models import Exists, OuterRef

    from gamedays.models import Association, Team

    shared = (
        Exists(Grant.objects.filter(user=OuterRef("pk"), preset="TEAM_ACCOUNT"))
        | Exists(Team.objects.filter(name__iexact=OuterRef("username")))
        | Exists(Association.objects.filter(abbr__iexact=OuterRef("username")))
    )
    return get_user_model().objects.filter(pk__in=user_ids).filter(shared)


class GrantQuerySet(models.QuerySet):
    def bulk_create(self, objs, *args, **kwargs):
        if kwargs.get("ignore_conflicts") or kwargs.get("update_conflicts"):
            # the database would skip rows silently, and each would still be audited
            raise GrantError("grants are created without ignore/update_conflicts")
        objs = list(objs)
        for obj in objs:
            derive_and_validate(obj)
        with transaction.atomic():
            created = super().bulk_create(objs, *args, **kwargs)
            refuse_shared_people_manage(objs)  # the combined state; rolls back
            _audit(objs, RoleAudit.GRANT)
        return created

    def update(self, **kwargs):
        if not IDENTITY_FIELDS & kwargs.keys():
            return super().update(**kwargs)
        rows = list(self)
        with transaction.atomic():
            old = [Grant(**{f: getattr(r, f) for f in AUDIT_FIELDS}) for r in rows]
            for row in rows:
                for name, value in kwargs.items():
                    setattr(row, name, value)
                derive_and_validate(row)
            fields = list(kwargs) + ["scope_key", "grant_key"]
            # a plain queryset: bulk_update calls .update() and would recurse here
            models.QuerySet(self.model, using=self.db).bulk_update(rows, fields)
            refuse_shared_people_manage(rows)  # the combined state; rolls back
            _audit(old, RoleAudit.REVOKE)  # a re-scope is a revoke plus a grant
            _audit(rows, RoleAudit.GRANT)
        return len(rows)

    def delete(self):
        raise GrantError("grants are removed only through Grant.objects.revoke()")

    def _delete_unchecked(self):
        return super().delete()


class _System:
    """Marks a change made by the system itself, not by a person."""

    def __repr__(self):
        return "SYSTEM"


# The explicit "no grantor": seed commands, migrations and tests pass ``by=SYSTEM``
# and skip the delegation rule (R66); ``RoleAudit.actor`` is NULL only then. Leaving
# ``by`` out of ``grant()``/``revoke()`` is a ``TypeError``, not a bypass (writing a
# row directly, e.g. ``create()``, is a system write by definition: no grantor).
SYSTEM = _System()


def _grantor(by):
    """The user behind ``by``, or ``None`` for ``SYSTEM``; anything else is refused."""
    if by is SYSTEM:
        return None
    if by is None:
        raise TypeError("by must be a user, or SYSTEM for a change made by the system")
    return by


class GrantManager(models.Manager.from_queryset(GrantQuerySet)):
    def grant(
        self,
        subject,
        *,
        by,
        preset=None,
        action=None,
        league=None,
        team=None,
        club=None,
        association=None,
        source="",
    ):
        """Create the grant (idempotent) and audit it. Returns ``(grant, created)``.

        ``by`` is the grantor: a user (R66 applies) or ``SYSTEM``. An existing
        identical grant is returned unchanged, whoever asks. ``source`` names
        where a seeded grant came from (``seed_roles``) and lands on its
        ``RoleAudit`` row; every other caller leaves it empty.
        """
        grantor = _grantor(by)
        row = self.model(
            user=subject,
            preset=preset,
            action=action,
            league=league,
            team=team,
            club=club,
            association=association,
            created_by=grantor,
        )
        row._audit_source = source
        derive_and_validate(row)
        found = dict(user=subject, grant_key=row.grant_key, scope_key=row.scope_key)
        existing = self.filter(**found).first()
        if existing is not None:
            return existing, False
        if grantor is not None:
            from access import policy
            from core.authz import Actor

            policy.check_grant(Actor(user=grantor), subject.pk, row)
        try:
            row.save()  # atomic, and audits
        except IntegrityError:  # a concurrent identical grant won
            return self.get(**found), False
        return row, True

    def revoke(self, grant, *, by):
        """Delete the grant; the ``post_delete`` signal audits it with ``by``."""
        grantor = _grantor(by)
        if grantor is not None:
            from access import policy
            from core.authz import Actor

            # judge the stored row, not a caller-built or stale instance
            grant = self.get(pk=grant.pk)
            policy.check_revoke(Actor(user=grantor), grant)
        actor_token, flag_token = _REVOKER.set(grantor), _REVOKING.set(True)
        try:
            self.filter(pk=grant.pk)._delete_unchecked()
        finally:
            _REVOKING.reset(flag_token)
            _REVOKER.reset(actor_token)


def scope_constraints(prefix: str):
    """CHECK constraints for a scope-bearing row (Grant, Invitation, request)."""
    return [
        models.CheckConstraint(
            condition=Q(preset__isnull=True)
            | Q(preset__in=list(catalogue.PRESET_KEYS)),
            name=f"access_{prefix}_known_preset",
        ),
        models.CheckConstraint(
            condition=(
                Q(preset__isnull=True)
                | Q(
                    preset__in=list(catalogue.PLATFORM_PRESETS),
                    league__isnull=True,
                    club__isnull=True,
                    team__isnull=True,
                    association__isnull=True,
                )
                | Q(
                    preset__in=list(catalogue.LEAGUE_PRESETS),
                    league__isnull=False,
                    club__isnull=True,
                    team__isnull=True,
                    association__isnull=True,
                )
                | Q(
                    preset__in=list(catalogue.CLUB_PRESETS),
                    league__isnull=True,
                    club__isnull=False,
                    team__isnull=True,
                    association__isnull=True,
                )
                | Q(
                    preset__in=list(catalogue.TEAM_PRESETS),
                    league__isnull=True,
                    club__isnull=True,
                    team__isnull=False,
                    association__isnull=True,
                )
                | Q(
                    preset__in=list(catalogue.ASSOCIATION_PRESETS),
                    league__isnull=True,
                    club__isnull=True,
                    team__isnull=True,
                    association__isnull=False,
                )
            ),
            name=f"access_{prefix}_preset_scope_shape",
        ),
        models.CheckConstraint(
            condition=(
                Q(
                    scope_key="sys",
                    league__isnull=True,
                    club__isnull=True,
                    team__isnull=True,
                    association__isnull=True,
                )
                | Q(
                    Exact(
                        Cast("scope_key", CharField()),
                        Concat(Value("league:"), Cast("league_id", CharField())),
                    ),
                    league__isnull=False,
                    club__isnull=True,
                    team__isnull=True,
                    association__isnull=True,
                )
                | Q(
                    Exact(
                        Cast("scope_key", CharField()),
                        Concat(Value("club:"), Cast("club_id", CharField())),
                    ),
                    league__isnull=True,
                    club__isnull=False,
                    team__isnull=True,
                    association__isnull=True,
                )
                | Q(
                    Exact(
                        Cast("scope_key", CharField()),
                        Concat(Value("team:"), Cast("team_id", CharField())),
                    ),
                    league__isnull=True,
                    club__isnull=True,
                    team__isnull=False,
                    association__isnull=True,
                )
                | Q(
                    Exact(
                        Cast("scope_key", CharField()),
                        Concat(
                            Value("association:"),
                            Cast("association_id", CharField()),
                        ),
                    ),
                    league__isnull=True,
                    club__isnull=True,
                    team__isnull=True,
                    association__isnull=False,
                )
            ),
            name=f"access_{prefix}_scope_shape",
        ),
    ]


class Grant(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="grants"
    )
    preset = models.CharField(
        max_length=32,
        null=True,
        blank=True,
        choices=[(k, k) for k in catalogue.PRESET_KEYS],
    )
    action = models.CharField(max_length=64, null=True, blank=True)
    # PROTECT: a league, club, team or association with grants cannot be deleted
    # until they are revoked (audited, last-holder rule). CASCADE would not work
    # on MySQL/MariaDB: the collector first sets nullable FKs to NULL there,
    # which the scope-shape CHECK constraints refuse.
    league = models.ForeignKey(
        "gamedays.League", null=True, blank=True, on_delete=models.PROTECT
    )
    club = models.ForeignKey(
        "gamedays.Club", null=True, blank=True, on_delete=models.PROTECT
    )
    team = models.ForeignKey(
        "gamedays.Team", null=True, blank=True, on_delete=models.PROTECT
    )
    association = models.ForeignKey(
        "gamedays.Association", null=True, blank=True, on_delete=models.PROTECT
    )
    scope_key = models.CharField(max_length=32, editable=False)
    grant_key = models.CharField(max_length=80, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    objects = GrantManager()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "grant_key", "scope_key"], name="access_grant_unique"
            ),
            models.CheckConstraint(
                condition=(
                    Q(preset__isnull=False, action__isnull=True)
                    | Q(preset__isnull=True, action__isnull=False)
                ),
                name="access_grant_preset_xor_action",
            ),
            models.CheckConstraint(
                condition=Q(preset__isnull=True)
                | Q(preset__in=list(catalogue.PRESET_KEYS)),
                name="access_grant_known_preset",
            ),
            models.CheckConstraint(
                condition=(
                    Q(preset__isnull=True)
                    | Q(
                        preset__in=list(catalogue.PLATFORM_PRESETS),
                        league__isnull=True,
                        club__isnull=True,
                        team__isnull=True,
                        association__isnull=True,
                    )
                    | Q(
                        preset__in=list(catalogue.LEAGUE_PRESETS),
                        league__isnull=False,
                        club__isnull=True,
                        team__isnull=True,
                        association__isnull=True,
                    )
                    | Q(
                        preset__in=list(catalogue.CLUB_PRESETS),
                        league__isnull=True,
                        club__isnull=False,
                        team__isnull=True,
                        association__isnull=True,
                    )
                    | Q(
                        preset__in=list(catalogue.TEAM_PRESETS),
                        league__isnull=True,
                        club__isnull=True,
                        team__isnull=False,
                        association__isnull=True,
                    )
                    | Q(
                        preset__in=list(catalogue.ASSOCIATION_PRESETS),
                        league__isnull=True,
                        club__isnull=True,
                        team__isnull=True,
                        association__isnull=False,
                    )
                ),
                name="access_grant_preset_scope_shape",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        scope_key="sys",
                        league__isnull=True,
                        club__isnull=True,
                        team__isnull=True,
                        association__isnull=True,
                    )
                    | Q(
                        # cast the column too: MySQL's CAST(.. AS char) takes the
                        # connection collation, and mixing it with the column's
                        # collation is error 1267
                        Exact(
                            Cast("scope_key", CharField()),
                            Concat(Value("league:"), Cast("league_id", CharField())),
                        ),
                        league__isnull=False,
                        club__isnull=True,
                        team__isnull=True,
                        association__isnull=True,
                    )
                    | Q(
                        Exact(
                            Cast("scope_key", CharField()),
                            Concat(Value("club:"), Cast("club_id", CharField())),
                        ),
                        league__isnull=True,
                        club__isnull=False,
                        team__isnull=True,
                        association__isnull=True,
                    )
                    | Q(
                        Exact(
                            Cast("scope_key", CharField()),
                            Concat(Value("team:"), Cast("team_id", CharField())),
                        ),
                        league__isnull=True,
                        club__isnull=True,
                        team__isnull=False,
                        association__isnull=True,
                    )
                    | Q(
                        Exact(
                            Cast("scope_key", CharField()),
                            Concat(
                                Value("association:"),
                                Cast("association_id", CharField()),
                            ),
                        ),
                        league__isnull=True,
                        club__isnull=True,
                        team__isnull=True,
                        association__isnull=False,
                    )
                ),
                name="access_grant_scope_shape",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        preset__isnull=False,
                        grant_key=Concat(Value("preset:"), "preset"),
                    )
                    | Q(
                        action__isnull=False,
                        grant_key=Concat(Value("action:"), "action"),
                    )
                ),
                name="access_grant_key_matches",
            ),
        ]
        indexes = [models.Index(fields=["user"], name="access_grant_user_idx")]

    _IDENTITY = (
        "user_id",
        "preset",
        "action",
        "league_id",
        "team_id",
        "club_id",
        "association_id",
    )

    @classmethod
    def from_db(cls, db, field_names, values, *args, **kwargs):
        row = super().from_db(db, field_names, values, *args, **kwargs)
        row._loaded = row._identity()
        return row

    def _identity(self):
        # what the row held when it was loaded; a deferred field is not compared
        return {f: self.__dict__[f] for f in self._IDENTITY if f in self.__dict__}

    def save(self, *args, **kwargs):
        is_new = self._state.adding
        if not is_new:
            changed = {
                f for f, v in self._loaded.items() if self.__dict__.get(f, v) != v
            }
            if changed:
                # a re-scope changes who holds what: it is a revoke plus a grant,
                # which only `Grant.objects.filter(...).update(...)` audits
                raise GrantError(
                    f"{sorted(changed)} cannot be changed with save(): "
                    "use Grant.objects.filter(...).update(...), which audits it"
                )
        derive_and_validate(self)
        with transaction.atomic():
            super().save(*args, **kwargs)
            if is_new:
                refuse_shared_people_manage([self])  # after the write; rolls back
                _audit([self], RoleAudit.GRANT, actor=self.created_by)
        self._loaded = self._identity()

    def delete(self, *args, **kwargs):
        raise GrantError("grants are removed only through Grant.objects.revoke()")

    def __str__(self):
        return f"{self.user_id}: {self.preset or self.action} @ {self.scope_key}"


def audit_removed_grant(sender, instance, **kwargs):
    """Every removal is audited: ``revoke()`` names the actor, a cascade does not."""
    revoking = _REVOKING.get()
    RoleAudit.objects.create(
        actor=_REVOKER.get() if revoking else None,
        subject_id=instance.user_id if revoking else None,
        subject_label=f"user:{instance.user_id}",
        preset_or_action=instance.preset or instance.action,
        scope_key=instance.scope_key,
        change=RoleAudit.REVOKE,
    )


post_delete.connect(
    audit_removed_grant, sender=Grant, dispatch_uid="access.audit_removed_grant"
)
