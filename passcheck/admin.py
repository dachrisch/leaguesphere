from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from passcheck.models import (
    EligibilityRule,
    TeamRelationship,
    PasscheckVerification,
    partners_outside_club,
)


class TeamRelationshipAdminForm(forms.ModelForm):
    """Refuse partner teams outside the team's club (club is the Verein)."""

    class Meta:
        model = TeamRelationship
        fields = "__all__"

    def clean(self):
        cleaned = super().clean()
        team = cleaned.get("team")
        partners = cleaned.get("additional_teams") or ()
        if team is not None and partners:
            outside = partners_outside_club(team, [partner.pk for partner in partners])
            if outside:
                raise ValidationError(
                    {"additional_teams": _("passcheck.team_relationship.club_mismatch")}
                )
        return cleaned


@admin.register(TeamRelationship)
class TeamRelationshipAdmin(admin.ModelAdmin):
    form = TeamRelationshipAdminForm


admin.site.register(EligibilityRule)
admin.site.register(PasscheckVerification)
