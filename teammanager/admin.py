from django.contrib import admin

from gamedays.models import (
    UserProfile,
    Permissions,
    UserPermissions,
    Achievement,
    PlayerAchievement,
)

# Register your models here.

admin.site.register(UserProfile)
admin.site.register(UserPermissions)
admin.site.register(Permissions)
admin.site.register(Achievement)


@admin.register(PlayerAchievement)
class PlayerAchievementAdmin(admin.ModelAdmin):
    # a select of every game is one query per option
    autocomplete_fields = ["game"]


# Register your models here.
