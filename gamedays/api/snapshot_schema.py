"""OpenAPI contract of GET /api/snapshot/, LeagueSphere's public API.

These serializers only *describe* the payload ``gamedays.api.snapshot`` builds;
nothing is serialized through them. ``test_snapshot_schema.py`` compares every
documented field with a real response in both directions, so a payload field
cannot appear or vanish without this file following.

``author`` and ``has_designer_state`` are served but are not part of the
contract; their descriptions say so.
"""

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
)
from rest_framework import serializers

from gamedays.models import Gameday

INCLUDE_TOKENS = ("games", "logs", "teams", "standings", "live")
NOT_CONTRACT = "Internal; not part of the contract and may be dropped."


def _nullable_int(**kwargs):
    return serializers.IntegerField(allow_null=True, **kwargs)


def _nullable_str(**kwargs):
    return serializers.CharField(allow_null=True, **kwargs)


class PublicSnapshotScopeSerializer(serializers.Serializer):
    """Echo of the parsed filters; ``null`` means unfiltered."""

    league = serializers.ListField(child=serializers.IntegerField(), allow_null=True)
    season = serializers.ListField(child=serializers.IntegerField(), allow_null=True)
    team = serializers.ListField(child=serializers.IntegerField(), allow_null=True)
    date_from = serializers.DateField(allow_null=True)
    date_to = serializers.DateField(allow_null=True)
    status = serializers.ListField(child=serializers.CharField(), allow_null=True)
    include = serializers.ListField(child=serializers.CharField())
    count = serializers.IntegerField(help_text="Number of gamedays in scope.")


class PublicSnapshotScoreSerializer(serializers.Serializer):
    home = serializers.IntegerField()
    away = serializers.IntegerField()


class PublicSnapshotResultSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    team_id = _nullable_int(help_text="Key into the `teams` map.")
    team_name = serializers.CharField(
        help_text="Short name valid on the gameday date, or a placeholder label."
    )
    fh = _nullable_int(help_text="Points scored in the first half.")
    sh = _nullable_int(help_text="Points scored in the second half.")
    pa = _nullable_int(help_text="Points against.")
    isHome = serializers.BooleanField()


class PublicSnapshotEventSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    sequence = serializers.IntegerField()
    seq = _nullable_int(
        help_text="Event-store sequence, or null for rows it did not write."
    )
    team = _nullable_str()
    event = serializers.CharField()
    player = _nullable_int(help_text="Jersey number.")
    input = _nullable_str()
    half = serializers.IntegerField()
    cop = serializers.BooleanField(help_text="Change of possession.")
    isDeleted = serializers.BooleanField()
    payload = serializers.DictField(
        allow_null=True, help_text="Reserved; currently always null here."
    )
    time = serializers.DateTimeField(help_text="UTC, on the gameday's date.")


class PublicSnapshotHalfSerializer(serializers.Serializer):
    score = serializers.IntegerField()
    entries = serializers.ListField(
        child=serializers.DictField(),
        help_text=(
            "Plays, newest first. Each has `sequence` and `time`, plus either "
            "scoring keys (e.g. `td`, `pat1`, `pat2`) holding the jersey number "
            "or null, or `cop`, `name` and `player`; `isDeleted` when corrected."
        ),
    )


class PublicSnapshotLogTeamSerializer(serializers.Serializer):
    id = _nullable_int()
    name = serializers.CharField()
    score = serializers.IntegerField()
    firsthalf = PublicSnapshotHalfSerializer()
    secondhalf = PublicSnapshotHalfSerializer()


class PublicSnapshotLogSerializer(serializers.Serializer):
    gameId = serializers.IntegerField()
    isFirstHalf = serializers.BooleanField()
    inPossession = _nullable_str()
    events = PublicSnapshotEventSerializer(many=True)
    home = PublicSnapshotLogTeamSerializer()
    away = PublicSnapshotLogTeamSerializer()


class PublicSnapshotLiveTeamSerializer(serializers.Serializer):
    id = _nullable_int()
    name = _nullable_str(help_text="Full team name.")
    full_name = _nullable_str()
    display_name = _nullable_str()
    formerly = serializers.CharField(required=False)
    score = _nullable_int()
    isInPossession = serializers.BooleanField()
    logo = _nullable_str(help_text="Site-relative URL.")
    fh = _nullable_int()
    sh = _nullable_int()


class PublicSnapshotTickSerializer(serializers.Serializer):
    text = serializers.CharField(
        help_text=(
            "Ticker text. Contains a player's last name next to the jersey "
            "number only where the league season enabled player names."
        )
    )
    type = serializers.CharField(help_text="Event category.")
    value = _nullable_int()
    team = _nullable_str(help_text="`home`, `away` or null.")
    time = serializers.CharField()


class PublicSnapshotLiveSerializer(serializers.Serializer):
    status = serializers.CharField()
    time = serializers.CharField(
        help_text="UTC start time, or the local HH:MM kick-off before the start."
    )
    home = PublicSnapshotLiveTeamSerializer()
    away = PublicSnapshotLiveTeamSerializer()
    ticks = PublicSnapshotTickSerializer(many=True, help_text="Latest 5 events.")


class PublicSnapshotGameSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    gameday = serializers.IntegerField()
    scheduled = serializers.TimeField(help_text="Local kick-off time.")
    field = serializers.IntegerField()
    officials = serializers.IntegerField(help_text="Id of the officiating team.")
    stage = serializers.CharField()
    standing = serializers.CharField()
    status = serializers.CharField(
        help_text="German label; `beendet` means the result is final."
    )
    results = PublicSnapshotResultSerializer(many=True)
    halftime_score = PublicSnapshotScoreSerializer()
    final_score = PublicSnapshotScoreSerializer()
    log = PublicSnapshotLogSerializer(
        required=False, help_text="Only with `include=logs`."
    )
    live = PublicSnapshotLiveSerializer(
        required=False,
        help_text="Only with `include=live`, for today's unfinished games.",
    )


class PublicSnapshotGamedaySerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    season = serializers.IntegerField()
    season_display = serializers.CharField()
    league = serializers.IntegerField()
    league_display = serializers.CharField()
    date = serializers.DateField()
    start = serializers.CharField(help_text="Local time, HH:MM.")
    format = serializers.CharField()
    author = serializers.IntegerField(help_text=NOT_CONTRACT)
    address = serializers.CharField(allow_blank=True)
    status = serializers.CharField()
    has_designer_state = serializers.BooleanField(help_text=NOT_CONTRACT)
    games = PublicSnapshotGameSerializer(
        many=True,
        required=False,
        help_text="Only with `include=games`, `logs` or `live`.",
    )


class PublicSnapshotFormerNameSerializer(serializers.Serializer):
    description = serializers.CharField()
    name = serializers.CharField()
    display_name = serializers.CharField(allow_blank=True)
    valid_from = serializers.DateField(allow_null=True)
    valid_until = serializers.DateField(help_text="Exclusive.")


class PublicSnapshotTeamSerializer(serializers.Serializer):
    name = serializers.CharField(help_text="Short name.")
    description = serializers.CharField(help_text="Full name.")
    logo = _nullable_str(help_text="Absolute URL.")
    club = _nullable_int()
    club_name = serializers.CharField(allow_blank=True)
    category = serializers.CharField(allow_blank=True)
    display_name = serializers.CharField()
    display_badge = serializers.CharField(allow_blank=True)
    display_suffix = serializers.CharField(allow_blank=True)
    former_names = PublicSnapshotFormerNameSerializer(many=True)


class PublicSnapshotReferenceSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    slug = serializers.CharField()
    name = serializers.CharField()


class PublicSnapshotStandingRowSerializer(serializers.Serializer):
    rank = serializers.IntegerField(help_text="1-based within the group.")
    group = _nullable_str()
    standing = _nullable_str(help_text="Group label, not a position.")
    team_id = serializers.IntegerField()
    team__description = serializers.CharField()
    team__formerly = serializers.CharField(allow_blank=True)
    wins = serializers.IntegerField()
    draws = serializers.IntegerField()
    losses = serializers.IntegerField()
    games_played = serializers.IntegerField()
    pf = serializers.FloatField(help_text="Points for; whole, may arrive as `12.0`.")
    pa = serializers.FloatField(help_text="Points against.")
    diff = serializers.FloatField()
    win_points = serializers.FloatField()
    win_quotient = serializers.FloatField()


class PublicSnapshotStandingSerializer(serializers.Serializer):
    league = PublicSnapshotReferenceSerializer()
    season = PublicSnapshotReferenceSerializer()
    ranking = serializers.ListField(
        child=serializers.CharField(), help_text="Tie-break step keys in order."
    )
    rows = PublicSnapshotStandingRowSerializer(many=True)


class PublicSnapshotSerializer(serializers.Serializer):
    schema_version = serializers.IntegerField()
    generated_at = serializers.DateTimeField()
    etag = serializers.CharField()
    scope = PublicSnapshotScopeSerializer()
    gamedays = PublicSnapshotGamedaySerializer(many=True)
    teams = serializers.DictField(
        child=PublicSnapshotTeamSerializer(),
        required=False,
        help_text="Only with `include=teams`; keyed by team id.",
    )
    standings = PublicSnapshotStandingSerializer(
        many=True, required=False, help_text="Only with `include=standings`."
    )


def _query(name, type_, description, **kwargs):
    return OpenApiParameter(
        name, type_, OpenApiParameter.QUERY, description=description, **kwargs
    )


SNAPSHOT_PARAMETERS = [
    _query(
        "team",
        OpenApiTypes.INT,
        "Gamedays in which the team plays, including unplayed fixtures.",
        many=True,
    ),
    _query("league", OpenApiTypes.INT, "Gamedays of the league.", many=True),
    _query("season", OpenApiTypes.INT, "Gamedays of the season (id).", many=True),
    _query(
        "year",
        OpenApiTypes.STR,
        "YYYY; seasons whose name starts with the year. No match gives an "
        "empty scope.",
        many=True,
    ),
    _query("date_from", OpenApiTypes.DATE, "Earliest gameday date, inclusive."),
    _query("date_to", OpenApiTypes.DATE, "Latest gameday date, inclusive."),
    _query(
        "status",
        OpenApiTypes.STR,
        "Gameday status. Drafts are never served.",
        many=True,
        enum=[value for value, _ in Gameday.STATUS_CHOICES],
    ),
    _query(
        "include",
        OpenApiTypes.STR,
        "Comma-separated opt-in parts of the payload. `live` implies `games`.",
        many=True,
        explode=False,
        enum=list(INCLUDE_TOKENS),
    ),
    OpenApiParameter(
        "If-None-Match",
        OpenApiTypes.STR,
        OpenApiParameter.HEADER,
        description="ETag of the last response; answers 304 when unchanged.",
    ),
    OpenApiParameter(
        "ETag",
        OpenApiTypes.STR,
        OpenApiParameter.HEADER,
        description="Changes whenever anything in the response changes.",
        response=[200, 304],
    ),
    OpenApiParameter(
        "Retry-After",
        OpenApiTypes.INT,
        OpenApiParameter.HEADER,
        description="Seconds to wait before the next request.",
        response=[429],
    ),
]

snapshot_schema = extend_schema(
    summary="Gamedays, games, results, teams and standings of a scope",
    description=(
        "LeagueSphere's public API: anonymous, read-only and readable "
        "cross-origin. A repeated filter is OR, different filters are AND. "
        "Unknown parameters are ignored; invalid values answer 400. Within "
        "`schema_version` 1 changes are additive only, so clients must "
        "tolerate new fields. Poll at most once a minute, only while games "
        "are live."
    ),
    parameters=SNAPSHOT_PARAMETERS,
    responses={
        200: PublicSnapshotSerializer,
        304: OpenApiResponse(description="Not modified since `If-None-Match`."),
        400: OpenApiResponse(
            OpenApiTypes.OBJECT,
            description="Invalid filter: an object of parameter name to message.",
        ),
        429: OpenApiResponse(
            OpenApiTypes.OBJECT, description="Rate limited; see `Retry-After`."
        ),
    },
)
