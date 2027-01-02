"""Association profile, hierarchy and append-only history.

Associations (Verbände) are the umbrella organisations above clubs and leagues
(IFAF → AFVD → Landesverbände).  The profile fields live here; league ownership
is ``League.association`` and representative national teams are
``Club.is_representative``.
"""

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import QuerySet
from django.utils.translation import gettext_lazy as _

from gamedays.constants import ASSOCIATION_HISTORY_ACTIONS
from gamedays.service.model_mixins import BumpUpdatedAtOnSaveMixin, unique_slug
from gamedays.validators import validate_club_homepage


class Association(BumpUpdatedAtOnSaveMixin, models.Model):
    abbr = models.CharField(max_length=10, unique=True)
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=100, unique=True, blank=True)
    logo = models.ImageField(
        _("gamedays.models.association_logo"),
        upload_to="association_logos",
        blank=True,
        null=True,
    )
    homepage = models.URLField(
        max_length=500, blank=True, default="", validators=[validate_club_homepage]
    )
    facebook = models.URLField(
        max_length=500, blank=True, default="", validators=[validate_club_homepage]
    )
    instagram = models.URLField(
        max_length=500, blank=True, default="", validators=[validate_club_homepage]
    )
    youtube = models.URLField(
        max_length=500, blank=True, default="", validators=[validate_club_homepage]
    )
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="children",
    )
    updated_at = models.DateTimeField(auto_now=True)

    objects: QuerySet["Association"] = models.Manager()

    class Meta:
        app_label = "gamedays"
        ordering = ["name", "pk"]

    def clean(self):
        super().clean()
        seen = {self.pk} if self.pk else set()
        parent = self.parent
        while parent is not None:
            if parent.pk == self.pk:
                raise ValidationError(
                    {"parent": _("gamedays.models.association_parent_self")}
                )
            if parent.pk in seen:
                raise ValidationError(
                    {"parent": _("gamedays.models.association_parent_cycle")}
                )
            seen.add(parent.pk)
            parent = parent.parent

    def save(self, *args, **kwargs):
        validate_club_homepage(self.homepage)
        validate_club_homepage(self.facebook)
        validate_club_homepage(self.instagram)
        validate_club_homepage(self.youtube)
        if not self.slug:
            self.slug = unique_slug(self, self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.pk}: {self.abbr} - {self.name}"


class AssociationHistoryEntry(models.Model):
    """Append-only association audit trail; written only by the history service."""

    association = models.ForeignKey(
        Association, on_delete=models.CASCADE, related_name="history"
    )
    actor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    action = models.CharField(max_length=40, choices=ASSOCIATION_HISTORY_ACTIONS)
    changes = models.JSONField(default=dict)
    note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "gamedays"
        ordering = ["-created_at", "-pk"]
