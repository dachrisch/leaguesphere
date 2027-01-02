from django.contrib import admin, messages
from django.db.models import Case, IntegerField, Value, When

from gamedays.forms import SeasonLeagueTeamForm
from gamedays.models import (
    Association,
    AssociationHistoryEntry,
    Club,
    FlagFunEvent,
    FlagFunRegistration,
    FlagFunRegistrationReferee,
    FlagFunRegistrationTeam,
    Gameday,
    Gameinfo,
    Gameresult,
    GameOfficial,
    GameSetup,
    TeamLog,
    Person,
    Team,
    League,
    Season,
    SeasonLeagueTeam,
    ResourceUrl,
    Tournament,
    TournamentRow,
    TournamentColumn,
    TournamentColumnGame,
)
from gamedays.service.device_lock import release_device_lock


@admin.register(Association)
class AssociationAdmin(admin.ModelAdmin):
    list_display = ("abbr", "name", "slug", "parent")
    search_fields = ("abbr", "name", "slug")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(AssociationHistoryEntry)
class AssociationHistoryEntryAdmin(admin.ModelAdmin):
    list_display = ("association", "action", "actor", "created_at")
    list_select_related = ("association", "actor")
    list_filter = ("action",)
    readonly_fields = (
        "association",
        "actor",
        "action",
        "changes",
        "note",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(League)
class LeagueAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "association")
    list_select_related = ("association",)
    search_fields = ("name", "slug", "association__abbr", "association__name")


admin.site.register(Club)
admin.site.register(Gameday)
admin.site.register(Person)
admin.site.register(Season)
admin.site.register(ResourceUrl)


# A select of every game is one query per option (``Gameinfo.__str__``): the
# add forms below took 9,000 queries with four seasons of games.
@admin.register(GameOfficial)
class GameOfficialAdmin(admin.ModelAdmin):
    autocomplete_fields = ["gameinfo"]


@admin.register(TeamLog)
class TeamLogAdmin(admin.ModelAdmin):
    autocomplete_fields = ["gameinfo"]


@admin.register(Team)
class TeamAdmin(admin.ModelAdmin):
    search_fields = (
        "name",
        "description",
        "display_name",
        "name_history__description",
        "name_history__name",
    )


@admin.register(Gameresult)
class GameresultAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "gameinfo",
        "gameday_name",
        "isHome",
        "team",
        "fh",
        "sh",
        "pa",
    )
    list_select_related = ("gameinfo__gameday", "gameinfo__officials", "team")
    autocomplete_fields = ["gameinfo"]
    search_fields = (
        "gameinfo__gameday__name",
        "gameinfo__standing",
        "team__name",
    )
    list_filter = ("isHome",)

    @admin.display(description="Gameday")
    def gameday_name(self, obj):
        return obj.gameinfo.gameday.name

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "team":
            object_id = request.resolver_match.kwargs.get("object_id")
            gameresult = (
                Gameresult.objects.select_related("gameinfo")
                .filter(pk=object_id)
                .first()
                if object_id
                else None
            )
            if gameresult:
                # Teams already appearing anywhere in this gameday's schedule are
                # almost always the fix for a wrong/placeholder team assignment
                # (see leaguesphere#1934) -- surface them first, but don't hide
                # the rest of the Team table in case the real fix is elsewhere.
                gameday_team_ids = list(
                    Gameresult.objects.filter(
                        gameinfo__gameday_id=gameresult.gameinfo.gameday_id
                    ).values_list("team_id", flat=True)
                )
                kwargs["queryset"] = Team.objects.annotate(
                    _in_gameday=Case(
                        When(pk__in=gameday_team_ids, then=Value(0)),
                        default=Value(1),
                        output_field=IntegerField(),
                    )
                ).order_by("_in_gameday", "name")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


class TournamentColumnGameInline(admin.TabularInline):
    model = TournamentColumnGame
    extra = 1
    fields = ("gameinfo", "order")
    autocomplete_fields = ["gameinfo"]
    ordering = ["order", "id"]


class TournamentColumnInline(admin.StackedInline):
    model = TournamentColumn
    extra = 0
    fields = ("title", "order")
    ordering = ["order", "id"]
    show_change_link = True


class TournamentRowInline(admin.StackedInline):
    model = TournamentRow
    extra = 0
    fields = ("title", "order")
    ordering = ["order", "id"]
    show_change_link = True


class ResourceUrlInline(admin.TabularInline):
    model = ResourceUrl
    extra = 1
    fields = ("url", "description")
    ordering = ["id"]


def _is_planned(status) -> bool:
    """``Geplant`` means "not started (yet)": the game is nobody's to score."""
    return str(status or "").strip().lower() == "geplant"


@admin.register(Gameinfo)
class GameinfoAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "gameday",
        "field",
        "scheduled",
        "stage",
        "standing",
        "status",
    )
    list_select_related = ("gameday", "officials")
    search_fields = ("id", "gameday__name", "stage", "standing")
    list_filter = ("status", "stage")
    actions = ["resave_to_repropagate"]

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "officials":
            # ``blank=True`` on the model, but the column is NOT NULL
            kwargs["required"] = True
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        """A game put back to ``Geplant`` is nobody's game.

        The device lock lives on the setup row and survives a status reset. A
        reset that kept it left the game startable for the old device only,
        while every other device was refused with "läuft auf einem anderen
        Gerät" — on the preparation screen, which has no release of its own.
        """
        super().save_model(request, obj, form, change)
        if _is_planned(obj.status) and release_device_lock(obj.pk):
            self.message_user(
                request,
                "Gerätesperre aufgehoben: das Spiel steht wieder allen Geräten offen.",
            )

    @admin.action(description="Re-run propagation (re-save selected completed games)")
    def resave_to_repropagate(self, request, queryset):
        # A plain .save() re-fires post_save, which re-runs
        # CanvasBracketProgressionService for completed games -- the same
        # "resave the feeding games" recipe used to manually repair
        # leaguesphere#1934, now doable from the UI instead of a shell.
        resaved = 0
        skipped = 0
        for gameinfo in queryset:
            if gameinfo.status == Gameinfo.STATUS_COMPLETED:
                gameinfo.save()
                resaved += 1
            else:
                skipped += 1
        if resaved:
            self.message_user(
                request, f"Re-saved {resaved} completed game(s); propagation re-run."
            )
        if skipped:
            self.message_user(
                request,
                f"Skipped {skipped} game(s) not marked '{Gameinfo.STATUS_COMPLETED}' "
                "(propagation only runs for completed games).",
                level=messages.WARNING,
            )


@admin.register(GameSetup)
class GameSetupAdmin(admin.ModelAdmin):
    """The device lock (``GameSetup.device_id``), findable and releasable.

    Bare registration listed only the model's ``__str__`` — a column of game
    ids ("9317", "9326", …) with no game, no gameday and no device. A staff
    member looking for the lock after a lost phone could not get to it; this
    changelist names the game and the action clears the lock.
    """

    list_display = (
        "id",
        "game",
        "gameday",
        "stage",
        "standing",
        "game_status",
        "device",
    )
    list_select_related = ("gameinfo", "gameinfo__gameday")
    autocomplete_fields = ["gameinfo"]
    search_fields = (
        "gameinfo__id",
        "gameinfo__gameday__name",
        "gameinfo__stage",
        "gameinfo__standing",
        "gameinfo__gameresult__team__name",
        "device_id",
    )
    list_filter = ("gameinfo__status",)
    actions = ["release_lock"]

    @admin.display(description="Spiel", ordering="gameinfo__id")
    def game(self, obj):
        return obj.gameinfo_id

    @admin.display(description="Spieltag", ordering="gameinfo__gameday__name")
    def gameday(self, obj):
        return obj.gameinfo.gameday

    @admin.display(description="Runde", ordering="gameinfo__stage")
    def stage(self, obj):
        return obj.gameinfo.stage

    @admin.display(description="Gruppe", ordering="gameinfo__standing")
    def standing(self, obj):
        return obj.gameinfo.standing

    @admin.display(description="Status", ordering="gameinfo__status")
    def game_status(self, obj):
        return obj.gameinfo.status

    @admin.display(description="Gerät (leer = frei)")
    def device(self, obj):
        return obj.device_id or "—"

    def get_search_results(self, request, queryset, search_term):
        # The team search crosses a reverse FK (a game has two results), so a
        # matching team would otherwise list the setup twice.
        queryset, may_have_duplicates = super().get_search_results(
            request, queryset, search_term
        )
        if may_have_duplicates:
            queryset = queryset.distinct()
        return queryset, False

    @admin.action(description="Gerätesperre freigeben (Gerät vergessen)")
    def release_lock(self, request, queryset):
        selected = queryset.count()
        released = queryset.exclude(device_id="").update(device_id="")
        if released:
            self.message_user(
                request,
                f"Gerätesperre für {released} Spiel(e) freigegeben. "
                "Danach schreibt das erste Gerät, das das Spiel öffnet.",
            )
        if selected - released:
            self.message_user(
                request,
                f"{selected - released} Spiel(e) waren bereits frei – nichts zu tun.",
                level=messages.WARNING,
            )


@admin.register(Tournament)
class TournamentAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "title",
        "location",
        "row_count",
        "show_league_name",
        "show_field",
    )
    search_fields = ("name", "title", "location")
    inlines = [TournamentRowInline, ResourceUrlInline]

    def row_count(self, obj):
        return obj.rows.count()

    row_count.short_description = "Rows"


@admin.register(TournamentRow)
class TournamentRowAdmin(admin.ModelAdmin):
    list_display = ("tournament", "order", "title", "column_count")
    list_select_related = ("tournament",)
    list_filter = ("tournament",)
    inlines = [TournamentColumnInline]

    def column_count(self, obj):
        return obj.columns.count()

    column_count.short_description = "Columns"


@admin.register(TournamentColumn)
class TournamentColumnAdmin(admin.ModelAdmin):
    list_display = ("row", "order", "title", "game_count")
    list_select_related = ("row", "row__tournament")
    list_filter = ("row__tournament",)
    inlines = [TournamentColumnGameInline]

    def game_count(self, obj):
        return obj.column_games.count()

    game_count.short_description = "Games"


@admin.register(TournamentColumnGame)
class TournamentColumnGameAdmin(admin.ModelAdmin):
    list_display = ("column", "gameinfo", "order")
    list_select_related = ("column", "column__row", "gameinfo", "gameinfo__gameday")
    autocomplete_fields = ["gameinfo"]


@admin.register(SeasonLeagueTeam)
class SeasonLeagueTeamAdmin(admin.ModelAdmin):
    form = SeasonLeagueTeamForm
    list_display = ("season", "league", "team_count", "team_list")
    list_select_related = ("season", "league")

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("teams")

    def team_count(self, obj):
        return len(obj.teams.all())

    team_count.short_description = "Team Anzahl"

    def team_list(self, obj):
        return ", ".join(sorted(team.description for team in obj.teams.all()))

    team_list.short_description = "Teams"


@admin.register(FlagFunRegistration)
class FlagFunRegistrationAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "team",
        "association",
        "tournament_name",
        "date_from",
        "date_to",
        "is_international",
        "withdrawn_at",
    )
    list_select_related = ("team", "association")
    search_fields = ("tournament_name", "team__description", "association__name")
    list_filter = ("is_international", "association")
    readonly_fields = (
        "created_by",
        "created_at",
        "updated_at",
        "withdrawn_by",
        "association",
        "team",
        "withdrawn_at",
    )

    def has_add_permission(self, request):
        return False


@admin.register(FlagFunRegistrationTeam)
class FlagFunRegistrationTeamAdmin(admin.ModelAdmin):
    list_display = ("id", "registration", "team", "name")
    list_select_related = ("registration", "team")


@admin.register(FlagFunRegistrationReferee)
class FlagFunRegistrationRefereeAdmin(admin.ModelAdmin):
    list_display = ("id", "registration", "official_id", "name")
    list_select_related = ("registration",)


@admin.register(FlagFunEvent)
class FlagFunEventAdmin(admin.ModelAdmin):
    list_display = ("id", "action", "outcome", "reason", "created_at")
    list_filter = ("action", "outcome")
    readonly_fields = (
        "actor_user",
        "action",
        "outcome",
        "reason",
        "metadata",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
