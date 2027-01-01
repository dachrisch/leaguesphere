import hashlib
import secrets

from django.contrib.auth.models import User
from django.db import models
from django.db.models import QuerySet, CASCADE
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from gamedays.constants import CLUB_HISTORY_ACTIONS, TeamCategory
from gamedays.models.club import (
    Club,
    ClubHistoryEntry,
    create_club_for_team,
    get_or_create_dummy_club,
    is_dummy_location,
)
from gamedays.models.team_leave import TeamFormerNamesMixin
from gamedays.service.fan_display import (
    club_brand,
    normalize_display_name,
    resolve_fan_display,
)
from gamedays.service.model_mixins import BumpUpdatedAtOnSaveMixin, unique_slug
from gamedays.service.stage_category import StageCategory, derive_legacy_stage_category
from gamedays.service.venue import venue_address_text


class Season(models.Model):
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=200, unique=True, blank=True)

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self, self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class League(models.Model):
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=200, unique=True, blank=True)

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self, self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Association(models.Model):
    abbr = models.CharField(max_length=10, unique=True)
    name = models.CharField(max_length=100)

    objects: QuerySet["Association"] = models.Manager()

    def __str__(self):
        return f"{self.pk}: {self.abbr} - {self.name}"


class Team(TeamFormerNamesMixin, BumpUpdatedAtOnSaveMixin, models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=255, unique=True)
    display_name = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text=_("gamedays.models.team_display_name_help"),
    )
    location = models.CharField(max_length=100)
    logo = models.ImageField(
        _("gamedays.models.team_logo"),
        upload_to="teammanager/logos",
        blank=True,
        null=True,
    )
    association = models.ForeignKey(Association, on_delete=models.DO_NOTHING, null=True)
    club = models.ForeignKey(
        Club,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="teams",
    )
    is_sg = models.BooleanField(default=False)
    # SG member clubs: public co-ownership, never a single Verein group for §59.
    sg_clubs = models.ManyToManyField(Club, related_name="sg_teams", blank=True)
    category = models.CharField(
        max_length=20,
        choices=TeamCategory.choices,
        blank=True,
        default="",
    )
    # The date of the last club change through the leave/rename workflow (#3266).
    club_changed_on = models.DateField(null=True, blank=True)
    # The public snapshot (include=teams) serves name/description/logo; its
    # ETag folds in Max(updated_at), so team edits must bump it.
    updated_at = models.DateTimeField(auto_now=True)

    objects: QuerySet["Team"] = models.Manager()

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.display_name = normalize_display_name(self.display_name or "")
        if not self.is_sg and self.club_id is None:
            if is_dummy_location(self.location):
                self.club = get_or_create_dummy_club()
            else:
                self.club = create_club_for_team(self.description, self.association_id)
        super().save(*args, **kwargs)

    @property
    def club_name(self) -> str:
        club = self.club
        return self.description if self.is_sg or not self.club_id else club_brand(club)

    @property
    def category_badge(self) -> str:
        """The short badge (Erwachsene, Damen, U13, …) or "" without a category."""
        return self.get_category_display() if self.category else ""

    @property
    def fan_display_name(self) -> str:
        return resolve_fan_display(self).full_name

    @property
    def display_logo(self):
        """The team's own logo, falling back to the club's; an SG never falls back.

        A readable team logo wins; otherwise the club logo is used. If neither
        file is readable, fall back to the stored team/club path so callers
        that check storage (snapshot, liveticker) can decide whether to serve
        it.
        """
        if self.logo and self.logo.name:
            try:
                if self.logo.storage.exists(self.logo.name):
                    return self.logo
            except OSError:
                pass
        if self.is_sg:
            return None
        if self.club_id and self.club.logo:
            try:
                if self.club.logo.storage.exists(self.club.logo.name):
                    return self.club.logo
            except OSError:
                return None
            return self.club.logo
        if self.logo and self.logo.name:
            return self.logo
        return None

    def clean(self):
        super().clean()
        from gamedays.service.sg_service import validate_team_model

        validate_team_model(self)

    class Meta:
        verbose_name = _("Team")
        verbose_name_plural = _("Teams")
        constraints = [
            models.CheckConstraint(
                condition=models.Q(is_sg=False) | models.Q(club__isnull=True),
                name="gamedays_team_sg_has_no_single_club",
            ),
            models.CheckConstraint(
                condition=models.Q(is_sg=True) | models.Q(club__isnull=False),
                name="gamedays_team_nonsg_has_club",
            ),
        ]


class SeasonLeagueTeam(models.Model):
    season = models.ForeignKey(Season, on_delete=models.CASCADE)
    league = models.ForeignKey(League, on_delete=models.CASCADE)
    teams = models.ManyToManyField(Team)

    class Meta:
        verbose_name = _("Saison-Liga-Team")
        verbose_name_plural = _("Saison-Liga-Teams")
        # One assignment per (season, league) (D8). Migration 0050 merged the
        # historic duplicates into the lowest pk before adding this.
        constraints = [
            models.UniqueConstraint(
                fields=["season", "league"], name="unique_season_league_team"
            )
        ]

    def __str__(self):
        return f"{self.season.name} {self.league} -> {self.teams.count()} Teams"


class GamedayQuerySet(models.QuerySet):
    """Gameday reads with the R5-1 visibility rule (D12).

    ``visible_to(actor)`` is the single draft rule: ``status != DRAFT`` for
    everyone, drafts by author or ``gameday.read_draft`` grant in a league
    whose ``visibility`` area is *on*; *off*/*shadow* keep R0-3's rule. It
    delegates to ``gamedays.service.draft_visibility`` (no ``access`` import).
    The default manager stays unfiltered, so every existing ``Gameday.objects``
    query is unchanged.
    """

    def visible_to(self, actor):
        # ``hide_drafts`` is the single rule and also records the *shadow*
        # comparison; a plain filter would skip that evidence.
        from gamedays.service.draft_visibility import hide_drafts

        return hide_drafts(self, actor)


class GamedayManager(models.Manager.from_queryset(GamedayQuerySet)):
    pass


class Gameday(models.Model):
    STATUS_DRAFT = "DRAFT"
    STATUS_PUBLISHED = "PUBLISHED"
    STATUS_IN_PROGRESS = "IN_PROGRESS"
    STATUS_COMPLETED = "COMPLETED"

    STATUS_CHOICES = [
        (STATUS_DRAFT, _("gamedays.models.gameday_status_draft")),
        (STATUS_PUBLISHED, _("gamedays.models.gameday_status_published")),
        (STATUS_IN_PROGRESS, _("gamedays.models.gameday_status_in_progress")),
        (STATUS_COMPLETED, _("gamedays.models.gameday_status_completed")),
    ]

    name = models.CharField(max_length=100)
    season = models.ForeignKey(Season, on_delete=models.CASCADE)
    league = models.ForeignKey(League, on_delete=models.CASCADE)
    date = models.DateField()
    start = models.TimeField()
    format = models.CharField(max_length=100, default="6_2", blank=True)
    author = models.ForeignKey(User, on_delete=models.SET_DEFAULT, default=1)
    address = models.TextField(default="", blank=True)
    venue = models.ForeignKey(
        Club,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="hosted_gamedays",
    )

    # Team applications (#3251). The window is per gameday; an empty window
    # means the gameday takes no applications at all. The override mirrors
    # OverrideOfficialGamedaySetting: NULL follows the league/season config,
    # True/False overrides it for this gameday.
    application_opens_at = models.DateTimeField(null=True, blank=True)
    application_closes_at = models.DateTimeField(null=True, blank=True)
    allow_teams_to_apply_override = models.BooleanField(
        null=True, blank=True, default=None
    )

    # Lifecycle fields
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT
    )
    published_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = GamedayManager()

    class Meta:
        ordering = ["date"]
        indexes = [
            models.Index(fields=["date"]),
        ]

    def __str__(self):
        return f"{self.pk}__{self.date} {self.name}"

    def save(self, *args, **kwargs):
        # auto_now only fires for fields Django actually writes: on a full save
        # that's every field, but a partial save() with update_fields=[...] skips
        # any field not listed. Force it in here so callers that pass a narrow
        # update_fields (e.g. syncing just name/date/start/address) still bump
        # updated_at -- generate_gameday_list_etag() depends on it to detect
        # changes to existing rows.
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            kwargs["update_fields"] = set(update_fields) | {"updated_at"}
        if self.venue_id and not (self.address or "").strip():
            if update_fields is None or "venue" in update_fields:
                venue = self.venue
                inherited = venue_address_text(venue) if venue is not None else ""
                if inherited:
                    self.address = inherited
                    if update_fields is not None:
                        kwargs["update_fields"] = set(kwargs["update_fields"]) | {
                            "address"
                        }
        super().save(*args, **kwargs)

    def has_entered_results(self) -> bool:
        """True if any game holds entered results — a score, a finished game, or a
        team log. These rows are CASCADE-deleted when the schedule is regenerated,
        so they gate the destructive actions (re-publish, unlock)."""
        has_scores = (
            Gameresult.objects.filter(gameinfo__gameday=self)
            .filter(
                models.Q(fh__isnull=False)
                | models.Q(sh__isnull=False)
                | models.Q(pa__isnull=False)
            )
            .exists()
        )
        if has_scores:
            return True
        if Gameinfo.objects.filter(gameday=self, gameFinished__isnull=False).exists():
            return True
        return TeamLog.objects.filter(gameinfo__gameday=self).exists()


class GamedayDesignerState(models.Model):
    """Visual designer state for draft gamedays."""

    gameday = models.OneToOneField(
        Gameday,
        on_delete=models.CASCADE,
        related_name="designer_state",
        primary_key=True,
    )

    state_data = models.JSONField(
        default=dict, help_text=_("gamedays.models.designer_state_help")
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    last_modified_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True
    )

    objects: QuerySet["GamedayDesignerState"] = models.Manager()

    @property
    def has_canvas(self) -> bool:
        """Whether anything was drawn; an opened but unused designer has nothing."""
        data = self.state_data
        return isinstance(data, dict) and bool(data.get("nodes") or data.get("swiss"))


class Gameinfo(BumpUpdatedAtOnSaveMixin, models.Model):
    STATUS_DRAFT = "DRAFT"
    STATUS_PUBLISHED = "Geplant"
    STATUS_IN_PROGRESS = "Gestartet"
    STATUS_COMPLETED = "beendet"

    # Retain "Geplant" for backward compatibility; define the new flow constants below.

    gameday = models.ForeignKey(Gameday, on_delete=models.CASCADE)
    scheduled = models.TimeField()
    field = models.PositiveSmallIntegerField()
    officials = models.ForeignKey(Team, on_delete=models.PROTECT, blank=True)
    status = models.CharField(max_length=100, default="Geplant")
    gameStarted = models.TimeField(null=True, blank=True)
    gameHalftime = models.TimeField(null=True, blank=True)
    gameFinished = models.TimeField(null=True, blank=True)
    stage = models.CharField(max_length=100)
    standing = models.CharField(max_length=100)
    designer_node_id = models.CharField(max_length=100, blank=True, default="")
    stage_category = models.CharField(
        max_length=20, choices=StageCategory.choices, blank=True, default=""
    )
    league_group = models.ForeignKey(
        "league_table.LeagueGroup", on_delete=CASCADE, null=True, default=None
    )
    in_possession = models.CharField(
        max_length=100, blank=True, null=True, default=None
    )
    updated_at = models.DateTimeField(auto_now=True)

    objects: QuerySet["Gameinfo"] = models.Manager()

    class Meta:
        indexes = [
            models.Index(fields=["officials"]),
            models.Index(fields=["gameday"]),
        ]

    def save(self, *args, **kwargs):
        if not self.stage_category:
            self.stage_category = derive_legacy_stage_category(self.stage)
        super().save(*args, **kwargs)

    def __str__(self):
        # a form that leaves the team empty still names the game in its errors
        officials = self.officials if self.officials_id else "-"
        return (
            f"{self.gameday_id}__{self.pk}__{self.field} - {self.scheduled}: {self.stage} / {self.standing} "
            f"- {officials} [{self.status}]"
        )


class Gameresult(BumpUpdatedAtOnSaveMixin, models.Model):
    gameinfo: Gameinfo = models.ForeignKey(Gameinfo, on_delete=models.CASCADE)
    team = models.ForeignKey(Team, on_delete=models.PROTECT, blank=True, null=True)
    fh = models.SmallIntegerField(null=True)
    sh = models.SmallIntegerField(null=True)
    pa = models.PositiveSmallIntegerField(null=True)
    isHome = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    objects: QuerySet["Gameresult"] = models.Manager()

    class Meta:
        indexes = [
            models.Index(fields=["gameinfo", "isHome"]),
            models.Index(fields=["gameinfo"]),
            models.Index(fields=["team"]),
        ]

    def __str__(self):
        # a game without a score yet, or with only its first half
        halves = [half for half in (self.fh, self.sh) if half is not None]
        score = sum(halves) if halves else "-"
        side = "Home" if self.isHome else "Away"
        return (
            f"{self.gameinfo.pk}__{self.gameinfo.field} {self.gameinfo.scheduled}: "
            f"{self.team} ({side}) -> {score} / {self.pa}"
        )


class GameOfficial(models.Model):
    gameinfo: Gameinfo = models.ForeignKey(Gameinfo, on_delete=models.CASCADE)
    official = models.ForeignKey(
        "officials.Official", on_delete=models.CASCADE, null=True, blank=True
    )
    name = models.CharField(max_length=100, null=True, blank=True)
    position = models.CharField(max_length=100)

    objects: QuerySet["GameOfficial"] = models.Manager()

    class Meta:
        indexes = [
            models.Index(fields=["gameinfo", "position"]),
        ]

    def __str__(self):
        name_or_official_name = (
            f"{self.official.last_name}, {self.official.first_name}"
            if self.official
            else f"{self.name} *"
        )
        return f"{self.gameinfo.pk}__{name_or_official_name} - {self.position}"


class GameSetup(models.Model):
    gameinfo = models.ForeignKey(Gameinfo, on_delete=models.CASCADE)
    ctResult = models.CharField(max_length=100)
    direction = models.CharField(max_length=100)
    fhPossession = models.CharField(max_length=100)
    # The quarterback each team will use (jersey number), a play-sheet aid not in the official record.
    qbHome = models.PositiveSmallIntegerField(null=True, blank=True)
    qbAway = models.PositiveSmallIntegerField(null=True, blank=True)
    homeCaptain = models.CharField(max_length=100, blank=True)
    awayCaptain = models.CharField(max_length=100, blank=True)
    hasFinalScoreChanged = models.BooleanField(default=False)
    note = models.TextField(default=None, blank=True, null=True)
    device_id = models.CharField(max_length=64, blank=True, default="")

    objects: QuerySet["GameSetup"] = models.Manager()

    def __str__(self):
        return f"{self.gameinfo.pk}"


class GameLogSubmission(models.Model):
    """One client submission; guarantees at-most-once log writes offline."""

    gameinfo = models.ForeignKey(Gameinfo, on_delete=models.CASCADE)
    client_id = models.UUIDField()
    # The purge command scans by age; without an index every run is a full
    # table scan of a table that grows with every log write.
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    objects: QuerySet["GameLogSubmission"] = models.Manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["gameinfo", "client_id"], name="unique_submission_per_game"
            )
        ]

    def __str__(self):
        return f"{self.gameinfo.pk}__{self.client_id}"


class TeamLog(BumpUpdatedAtOnSaveMixin, models.Model):
    gameinfo: Gameinfo = models.ForeignKey(Gameinfo, on_delete=models.CASCADE)
    team = models.ForeignKey(Team, on_delete=models.PROTECT, blank=True, null=True)
    sequence = models.PositiveSmallIntegerField()
    player = models.PositiveSmallIntegerField(null=True, blank=True)
    event = models.CharField(max_length=100, blank=False)
    input = models.CharField(max_length=500, default="", null=True)
    value = models.PositiveSmallIntegerField(default=0, blank=True)
    cop = models.BooleanField(default=False)
    half = models.PositiveSmallIntegerField()
    isDeleted = models.BooleanField(default=False)
    created_time = models.TimeField(default=timezone.now)
    # Who recorded the row. The log outlives its users (R3-4): deleting a user
    # leaves their rows authorless instead of rewriting them to user 1, as
    # ``GameEvent.author`` does. ``None`` with ``official`` set is a Moodle-only
    # referee's row: ``author`` is a ``User`` FK and cannot hold one.
    author = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, default=None
    )
    official = models.ForeignKey(
        "officials.Official",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    updated_at = models.DateTimeField(auto_now=True)

    objects: QuerySet["TeamLog"] = models.Manager()

    def __str__(self):
        if self.cop:
            return (
                f"{self.gameinfo.pk}__{self.team}#{self.sequence} {self.event} - Half: {self.half}"
                f"{' [DELETED]' if self.isDeleted else ''}"
            )
        return (
            f"{self.gameinfo.pk}__{self.team}#{self.sequence} {self.event} Player: {self.player} "
            f"Value: {self.value} - Half: {self.half}{' [DELETED]' if self.isDeleted else ''}"
        )


class UserProfile(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True)
    avatar = models.ImageField(
        _("gamedays.models.user_profile_avatar"),
        upload_to="media/teammanager/avatars",
        blank=True,
        null=True,
    )
    team = models.ForeignKey(Team, on_delete=models.PROTECT, null=True)
    firstname = models.CharField(max_length=20, null=True)
    lastname = models.CharField(max_length=20, null=True)
    playernumber = models.IntegerField(null=True)
    position = models.CharField(max_length=20, blank=True, null=True)
    location = models.CharField(max_length=20, blank=True, null=True)
    birth_date = models.DateField(null=True, blank=True)

    objects: QuerySet = models.Manager()

    def get_permisions(self):
        permissions = list(UserPermissions.objects.filter(user=self))
        return permissions

    def check_teammanager(self):
        permisssions = self.get_permisions()
        is_teammanager = False
        for permission in permisssions:
            if permission.permission.name == "Teammanager":
                is_teammanager = True
        return is_teammanager

    def __str__(self):
        return f"{self.team.name}: {self.firstname} {self.lastname}"


class Permissions(models.Model):
    name = models.CharField(max_length=20)

    objects: QuerySet = models.Manager()

    def __str__(self):
        return self.name


class UserPermissions(models.Model):
    permission = models.ForeignKey(Permissions, on_delete=models.CASCADE)
    user = models.ForeignKey(UserProfile, on_delete=models.CASCADE)

    objects: QuerySet = models.Manager()

    def __str__(self):
        return f"{self.permission.name}: {self.user.firstname} {self.user.lastname}"


class Achievement(models.Model):
    name = models.CharField(max_length=20, blank=False, null=False)

    objects: QuerySet = models.Manager()

    def __str__(self):
        return self.name


class PlayerAchievement(models.Model):
    achievement = models.ForeignKey(
        Achievement, blank=False, null=False, on_delete=models.CASCADE
    )
    player = models.ForeignKey(
        UserProfile, blank=False, null=False, on_delete=models.CASCADE
    )
    value = models.IntegerField(blank=False, null=False)
    game = models.ForeignKey(
        Gameinfo, null=False, blank=False, on_delete=models.CASCADE
    )

    def __str__(self):
        return (
            self.achievement.name
            + " "
            + self.player.lastname
            + " "
            + self.player.firstname
            + " "
            + str(self.value)
        )


class Person(models.Model):
    FEMALE = 1
    MALE = 2

    SEX_CHOICES = [
        (FEMALE, _("gamedays.models.person_sex_female")),
        (MALE, _("gamedays.models.person_sex_male")),
    ]

    first_name = models.CharField(max_length=50)
    last_name = models.CharField(max_length=50)
    sex = models.IntegerField(choices=SEX_CHOICES, null=True, blank=True, default=None)
    year_of_birth = models.PositiveIntegerField(null=True, blank=True, default=None)
    # The player's own Django account (R7, D11: derives PLAYER). Links come only
    # from the reviewed identity audit (R2-6), never from a name or username.
    user = models.OneToOneField(
        User,
        null=True,
        blank=True,
        default=None,
        # not offered in the admin or model forms: no hand-made links
        editable=False,
        on_delete=models.SET_NULL,
        related_name="person",
    )

    objects: QuerySet["Person"] = models.Manager()


class ResourceUrl(models.Model):
    gameday = models.ForeignKey(
        Gameday, null=True, blank=True, on_delete=models.CASCADE
    )
    tournament = models.ForeignKey(
        "Tournament", null=True, blank=True, on_delete=models.CASCADE
    )

    url = models.URLField(
        max_length=500, help_text=_("gamedays.models.resource_url_help")
    )
    description = models.CharField(
        max_length=50, help_text=_("gamedays.models.resource_description_help")
    )

    objects: QuerySet["ResourceUrl"] = models.Manager()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(gameday__isnull=False, tournament__isnull=True)
                    | models.Q(gameday__isnull=True, tournament__isnull=False)
                ),
                name="resourceurl_exactly_one_parent",
            ),
        ]

    def __str__(self):
        if self.gameday_id:
            return f"{self.gameday.pk}__{self.pk} - {self.description} -> {self.url}"
        return f"Tournament {self.tournament.pk}__{self.pk} - {self.description} -> {self.url}"


class Tournament(models.Model):
    name = models.CharField(max_length=200)
    title = models.CharField(max_length=200, blank=True, default="")
    location = models.CharField(max_length=200, blank=True, default="")
    description = models.TextField(blank=True, default="")
    show_league_name = models.BooleanField(default=False)
    show_field = models.BooleanField(default=False)

    objects: QuerySet["Tournament"] = models.Manager()

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class TournamentRow(models.Model):
    tournament = models.ForeignKey(
        Tournament, on_delete=models.CASCADE, related_name="rows"
    )
    title = models.CharField(max_length=200, blank=True, default="")
    order = models.PositiveIntegerField(default=0)

    objects: QuerySet["TournamentRow"] = models.Manager()

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return (
            f"{self.tournament.name} - Row {self.order}: {self.title or '(untitled)'}"
        )


class TournamentColumn(models.Model):
    row = models.ForeignKey(
        TournamentRow, on_delete=models.CASCADE, related_name="columns"
    )
    title = models.CharField(max_length=200, blank=True, default="")
    order = models.PositiveIntegerField(default=0)

    objects: QuerySet["TournamentColumn"] = models.Manager()

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.row} / Col {self.order}: {self.title or '(untitled)'}"


class TournamentColumnGame(models.Model):
    column = models.ForeignKey(
        TournamentColumn, on_delete=models.CASCADE, related_name="column_games"
    )
    gameinfo = models.ForeignKey(Gameinfo, on_delete=models.CASCADE)
    order = models.PositiveIntegerField(default=0)

    objects: QuerySet["TournamentColumnGame"] = models.Manager()

    class Meta:
        ordering = ["order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["column", "gameinfo"], name="unique_gameinfo_per_column"
            ),
        ]

    def __str__(self):
        return f"{self.column} -> Gameinfo #{self.gameinfo_id} (pos {self.order})"


class GamedayNotice(models.Model):
    """The one public notice (or cancellation) of a gameday.

    Staff set or clear it on the gameday edit page; the public ticker banner
    (F5.2) reads it and push followers get one alert (F5.3). Every save or
    clear goes through ``gamedays.service.gameday_notice.save_notice``, which
    bumps ``Gameday.updated_at`` so the gameday list ETag stays fresh.
    """

    KIND_INFO = "info"
    KIND_CANCEL = "cancel"
    KIND_CHOICES = [
        (KIND_INFO, "Info"),
        (KIND_CANCEL, "Absage"),
    ]
    MESSAGE_MAX_LENGTH = 280

    gameday = models.OneToOneField(
        Gameday, on_delete=models.CASCADE, related_name="notice"
    )
    kind = models.CharField(max_length=10, choices=KIND_CHOICES, default=KIND_INFO)
    message = models.CharField(max_length=280, blank=True, default="")
    updated_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True
    )
    updated_at = models.DateTimeField(auto_now=True)

    def content_ref(self) -> str:
        """Stable short version of the content (push dedupe and staleness)."""
        content = f"{self.kind}:{self.message}".encode()
        return hashlib.sha256(content).hexdigest()[:16]

    def __str__(self):
        return f"{self.gameday_id}: {self.kind} {self.message[:40]}"


def hash_application_token(token: str) -> str:
    """SHA-256 of a link token; only the hash is stored (#3251)."""
    return hashlib.sha256(token.encode()).hexdigest()


class GamedayApplicationLink(models.Model):
    """Shareable, revocable application link of a gameday (#3251).

    Mirrors ``access.JoinLink``: only the token's SHA-256 is stored, so the
    link is shown once, on creation or regeneration (which invalidates the old
    one). Applications are accepted only while the gameday's application
    window is open; the optional expiry narrows the link itself further.
    Anyone with the link may apply for a league team without an account -- the
    organizer reviews the applications.
    """

    gameday = models.OneToOneField(
        Gameday, on_delete=models.CASCADE, related_name="application_link"
    )
    created_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    token_hash = models.CharField(max_length=64, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    def new_token(self) -> str:
        """Set a fresh token; return it (never stored). The caller saves."""
        token = secrets.token_urlsafe(32)
        self.token_hash = hash_application_token(token)
        return token

    @property
    def is_usable(self) -> bool:
        return self.revoked_at is None and (
            self.expires_at is None or self.expires_at > timezone.now()
        )

    def __str__(self):
        return f"application link for gameday {self.gameday_id}"


class TeamApplication(models.Model):
    """One team's application for one gameday (#3251).

    Mirrors ``OfficialGamedaySignup``: one row per (gameday, team), timestamped
    with ``created_at`` -- the FIFO order the organizer reviews in. Withdrawing
    deletes the row (like cancelling a signup), so a team may apply again.
    """

    SOURCE_SIGN_IN = "SIGN_IN"
    SOURCE_LINK = "LINK"
    SOURCE_CHOICES = [
        (SOURCE_SIGN_IN, _("gamedays.models.application_source_sign_in")),
        (SOURCE_LINK, _("gamedays.models.application_source_link")),
    ]

    gameday = models.ForeignKey(
        Gameday, on_delete=models.CASCADE, related_name="team_applications"
    )
    team = models.ForeignKey(
        Team, on_delete=models.CASCADE, related_name="gameday_applications"
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    created_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    source = models.CharField(
        max_length=10, choices=SOURCE_CHOICES, default=SOURCE_SIGN_IN
    )

    class Meta:
        ordering = ["created_at", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["gameday", "team"],
                name="unique_team_application_per_gameday",
            ),
        ]
        verbose_name = _("gamedays.models.team_application")
        verbose_name_plural = _("gamedays.models.team_applications")

    def __str__(self):
        return f"{self.team} -> {self.gameday} ({self.created_at:%Y-%m-%d %H:%M})"


from gamedays.models.team_leave import (
    TeamLeaveRenameRequest,
    TeamNameHistory,
)  # noqa: E402,F401
from gamedays.models.flagfun import (  # noqa: E402,F401
    FlagFunEvent,
    FlagFunRegistration,
    FlagFunRegistrationReferee,
    FlagFunRegistrationTeam,
)
