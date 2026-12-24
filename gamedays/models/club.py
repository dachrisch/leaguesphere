"""Club identity and its append-only history (split to respect the source budget)."""

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q, QuerySet
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _

from gamedays.constants import CLUB_HISTORY_ACTIONS
from gamedays.service.model_mixins import BumpUpdatedAtOnSaveMixin
from gamedays.service.venue import VENUE_ADDRESS_FIELDS
from gamedays.validators import validate_club_homepage


class Club(BumpUpdatedAtOnSaveMixin, models.Model):
    """A Verein: the identity one or more teams belong to.

    Public data (like ``Association``), so it has no league tenant. Teams
    point here with a nullable FK during rollout; the club is the source of
    truth for the Verein grouping that §59 reads through
    ``core.roster_port.club_groups``.

    A team's club must be changed through ``Team.save()``: ``queryset.update()``
    (and the ``SET_NULL`` of a club delete) bypass it and do not bump
    ``Team.updated_at``, which the snapshot ETag reads. The future club
    management UI has to save teams, not update() them.

    Venue coordinates (#3245): one club has one venue. ``save()`` geocodes a
    changed/new venue address through Nominatim unless the manual override is
    on or coordinates were supplied manually.
    """

    name = models.CharField(max_length=255, unique=True)
    display_name = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text=_("gamedays.models.club_display_name_help"),
    )
    slug = models.SlugField(max_length=255, unique=True, blank=True)
    logo = models.ImageField(
        _("gamedays.models.club_logo"),
        upload_to="teammanager/club_logos",
        blank=True,
        null=True,
    )
    homepage = models.URLField(
        max_length=500, blank=True, default="", validators=[validate_club_homepage]
    )
    email = models.EmailField(blank=True, default="")
    facebook = models.URLField(
        max_length=500, blank=True, default="", validators=[validate_club_homepage]
    )
    instagram = models.URLField(
        max_length=500, blank=True, default="", validators=[validate_club_homepage]
    )
    youtube = models.URLField(
        max_length=500, blank=True, default="", validators=[validate_club_homepage]
    )
    street = models.CharField(max_length=255, blank=True, default="")
    postal_code = models.CharField(max_length=20, blank=True, default="")
    city = models.CharField(max_length=100, blank=True, default="")
    country = models.CharField(max_length=100, blank=True, default="")
    venue_name = models.CharField(max_length=255, blank=True, default="")
    venue_street = models.CharField(max_length=255, blank=True, default="")
    venue_postal_code = models.CharField(max_length=20, blank=True, default="")
    venue_city = models.CharField(max_length=100, blank=True, default="")
    venue_country = models.CharField(max_length=100, blank=True, default="")
    venue_latitude = models.DecimalField(
        _("gamedays.models.club_venue_latitude"),
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        validators=[MinValueValidator(-90), MaxValueValidator(90)],
        help_text=_("gamedays.models.club_venue_latitude_help"),
    )
    venue_longitude = models.DecimalField(
        _("gamedays.models.club_venue_longitude"),
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        validators=[MinValueValidator(-180), MaxValueValidator(180)],
        help_text=_("gamedays.models.club_venue_longitude_help"),
    )
    venue_coordinate_override = models.BooleanField(
        default=False,
        help_text=_("gamedays.models.club_venue_coordinate_override_help"),
    )
    venue_geocoded_address = models.CharField(
        max_length=600, blank=True, default="", editable=False
    )
    association = models.ForeignKey(
        "gamedays.Association",
        on_delete=models.DO_NOTHING,
        null=True,
        blank=True,
    )
    updated_at = models.DateTimeField(auto_now=True)

    objects: QuerySet["Club"] = models.Manager()

    def clean(self):
        super().clean()
        errors = {}
        has_latitude = self.venue_latitude is not None
        has_longitude = self.venue_longitude is not None
        if has_latitude != has_longitude:
            errors["venue_latitude"] = _("gamedays.models.club_venue_coordinates_pair")
        if self.venue_coordinate_override and not (has_latitude and has_longitude):
            errors["venue_coordinate_override"] = _(
                "gamedays.models.club_venue_override_requires_coordinates"
            )
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        validate_club_homepage(self.homepage)
        if not self.slug:
            self.slug = slugify(self.name)
        update_fields = kwargs.get("update_fields")
        if update_fields is None or set(update_fields) & set(VENUE_ADDRESS_FIELDS):
            from gamedays.service.venue_geocoding import sync_club_venue

            if sync_club_venue(self) and update_fields is not None:
                kwargs["update_fields"] = set(update_fields) | {
                    "venue_latitude",
                    "venue_longitude",
                    "venue_geocoded_address",
                }
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name

    class Meta:
        app_label = "gamedays"
        verbose_name = _("Club")
        verbose_name_plural = _("Clubs")
        ordering = ["name"]


DUMMY_CLUB_NAME = "dummy"
DUMMY_LOCATION = "dummy"


def is_dummy_value(value) -> bool:
    return str(value or "").strip().casefold() == DUMMY_LOCATION


def is_dummy_location(location) -> bool:
    return is_dummy_value(location)


def is_dummy_club(club) -> bool:
    return club is not None and (
        is_dummy_value(getattr(club, "name", ""))
        or is_dummy_value(getattr(club, "slug", ""))
    )


def get_or_create_dummy_club() -> Club:
    """Return the shared placeholder club for teams with location ``dummy``."""
    dummy = (
        Club.objects.filter(
            Q(name__iexact=DUMMY_CLUB_NAME) | Q(slug__iexact=DUMMY_CLUB_NAME)
        )
        .order_by("pk")
        .first()
    )
    if dummy is not None:
        return dummy
    return Club.objects.create(name=DUMMY_CLUB_NAME, slug=DUMMY_CLUB_NAME)


def create_club_for_team(description, association_id=None) -> Club:
    """Create a standalone club for a team that has no club yet."""
    base = (description or "").strip() or "Team"
    name = base
    counter = 2
    while Club.objects.filter(name=name).exists():
        name = f"{base} ({counter})"
        counter += 1
    base_slug = slugify(name) or "club"
    slug = base_slug
    counter = 2
    while Club.objects.filter(slug=slug).exists():
        slug = f"{base_slug}-{counter}"
        counter += 1
    return Club.objects.create(name=name, slug=slug, association_id=association_id)


class ClubHistoryEntry(models.Model):
    """Append-only club audit trail (#3252); written only by ClubHistoryService.
    Rows follow their Club (CASCADE): deleting a club removes its own history.
    """

    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="history")
    actor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    action = models.CharField(max_length=40, choices=CLUB_HISTORY_ACTIONS)
    changes = models.JSONField(default=dict)
    note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "gamedays"
        ordering = ["-created_at"]
