from django.contrib import admin

from roster.models import (
    PassNumberChangeRequest,
    Player,
    PlayerBan,
    PlayerHistoryEntry,
    Playerlist,
    PlayerlistGameday,
    PlayerlistTransfer,
)


@admin.register(Player)
class PlayerAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "person",
        "pass_number",
        "foreigner_marker",
        "has_youth_pass",
    )
    search_fields = ("pass_number", "person__first_name", "person__last_name")


@admin.register(Playerlist)
class PlayerlistAdmin(admin.ModelAdmin):
    list_display = ("id", "team", "player", "jersey_number", "season", "left_on")
    list_select_related = ("team", "player__person", "season")
    autocomplete_fields = ["player"]
    list_filter = ("season", "left_on")
    search_fields = ("player__pass_number", "player__person__last_name")


@admin.register(PlayerlistGameday)
class PlayerlistGamedayAdmin(admin.ModelAdmin):
    list_display = ("id", "playerlist", "gameday", "gameday_jersey")
    list_select_related = ("playerlist__team", "playerlist__player__person", "gameday")
    autocomplete_fields = ["playerlist"]


@admin.register(PlayerlistTransfer)
class PlayerlistTransferAdmin(admin.ModelAdmin):
    list_display = ("id", "current_team", "new_team", "status", "created_at")
    list_select_related = (
        "current_team__team",
        "current_team__player__person",
        "new_team",
    )
    autocomplete_fields = ["current_team"]
    list_filter = ("status",)


@admin.register(PlayerBan)
class PlayerBanAdmin(admin.ModelAdmin):
    list_display = ("id", "player", "ban_type", "start_date", "end_date", "lifted_at")
    list_select_related = ("player__person",)
    autocomplete_fields = ["player"]
    list_filter = ("ban_type", "lifted_at")
    search_fields = ("player__pass_number", "player__person__last_name", "note")


@admin.register(PassNumberChangeRequest)
class PassNumberChangeRequestAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "player",
        "requested_number",
        "status",
        "requested_by",
        "created_at",
        "decided_by",
    )
    list_filter = ("status",)
    list_select_related = ("player__person", "requested_by", "decided_by")
    autocomplete_fields = ["player", "playerlist"]
    search_fields = ("player__pass_number", "player__person__last_name", "note")


@admin.register(PlayerHistoryEntry)
class PlayerHistoryEntryAdmin(admin.ModelAdmin):
    list_display = ("id", "player", "action", "actor", "created_at")
    list_select_related = ("player__person", "actor")
    autocomplete_fields = ["player", "playerlist"]
    list_filter = ("action",)
