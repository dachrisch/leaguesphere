from django.contrib import admin

from roster.models import (
    Player,
    PlayerBan,
    PlayerHistoryEntry,
    Playerlist,
    PlayerlistGameday,
    PlayerlistTransfer,
)


@admin.register(Player)
class PlayerAdmin(admin.ModelAdmin):
    list_display = ("id", "person", "pass_number")
    search_fields = ("pass_number", "person__first_name", "person__last_name")


@admin.register(Playerlist)
class PlayerlistAdmin(admin.ModelAdmin):
    list_display = ("id", "team", "player", "jersey_number", "season", "left_on")
    list_filter = ("season", "left_on")
    search_fields = ("player__pass_number", "player__person__last_name")


@admin.register(PlayerlistGameday)
class PlayerlistGamedayAdmin(admin.ModelAdmin):
    list_display = ("id", "playerlist", "gameday", "gameday_jersey")


@admin.register(PlayerlistTransfer)
class PlayerlistTransferAdmin(admin.ModelAdmin):
    list_display = ("id", "current_team", "new_team", "status", "created_at")
    list_filter = ("status",)


@admin.register(PlayerBan)
class PlayerBanAdmin(admin.ModelAdmin):
    list_display = ("id", "player", "ban_type", "start_date", "end_date", "lifted_at")
    list_filter = ("ban_type", "lifted_at")
    search_fields = ("player__pass_number", "player__person__last_name", "note")


@admin.register(PlayerHistoryEntry)
class PlayerHistoryEntryAdmin(admin.ModelAdmin):
    list_display = ("id", "player", "action", "actor", "created_at")
    list_filter = ("action",)
