"""Admin is where a league manager prepares its crew labels.

The scorecard's preparation screen offers a league's `CrewPosition` rows in
`order` and shows `label`. `position` stays the exact `GameOfficial.position`
wire value, so it is easy to get wrong by hand: `manage.py seed_crew_positions`
pre-fills the standard slots, and this page renames and reorders them.

Rows are overrides on top of the built-in defaults — relabelling "Referee" keeps
the other four slots, and a new position is added after them. No row can remove
a default position; that is the crew-template/count layer, not this one.
"""

from django.contrib import admin

from officials.models import (
    CrewPosition,
    MoodleCourseSignup,
    Official,
    OfficialLicense,
    OfficialLicenseHistory,
)

admin.site.register(Official)
admin.site.register(OfficialLicense)
admin.site.register(OfficialLicenseHistory)


@admin.register(CrewPosition)
class CrewPositionAdmin(admin.ModelAdmin):
    list_display = ("league", "order", "label", "position", "required")
    # Labels and flags are the part a league manager changes most; keeping them
    # editable in the list saves opening five forms per league.
    list_editable = ("order", "label", "required")
    list_filter = ("league", "required")
    list_select_related = ("league",)
    search_fields = ("league__name", "label", "position")
    ordering = ("league__name", "order", "id")


@admin.register(MoodleCourseSignup)
class MoodleCourseSignupAdmin(admin.ModelAdmin):
    """Written by the Moodle sync only; shown to check what it stored."""

    list_display = ("course_name", "external_id", "course_end_date", "synced_at")
    search_fields = ("external_id", "course_name")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
