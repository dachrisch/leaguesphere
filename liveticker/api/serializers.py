from datetime import datetime

import base64
import binascii

from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.fields import (
    BooleanField,
    CharField,
    IntegerField,
    ListField,
    SerializerMethodField,
    UUIDField,
)
from rest_framework.serializers import Serializer, ValidationError

from gamedays.models import SeasonLeagueTeam, Team
from gamedays.service.utils import utc_time_as_iso
from gameevents.service.legacy import LEGACY_EVENTS
from gameevents.service.vocabulary import (
    CHALLENGE,
    CLOCK,
    FIELD_POSITION,
    FIRST_DOWN,
    INTERCEPTION,
    OVERTIME_START,
    PASS,
    PASS_INCOMPLETE,
    PAT1,
    PAT2,
    PENALTY,
    RUN,
    SACK,
    TIMEOUT,
    TOUCHDOWN,
    TURNOVER,
)
from liveticker.service.push_endpoint import validate_push_endpoint

# The rows whose ``input`` is part of the story rather than bookkeeping (the
# play-by-play, the clocks and the penalty name).
_EVENTS_WITH_INPUT = frozenset(
    {
        TIMEOUT,
        CLOCK,
        PENALTY,
        PASS,
        PASS_INCOMPLETE,
        RUN,
        SACK,
        TOUCHDOWN,
        FIRST_DOWN,
        CHALLENGE,
        FIELD_POSITION,
        INTERCEPTION,
    }
)

# The two conversions. A conversion with ``value`` 0 is a miss: it says so and
# names the defender, so its input belongs to the story too.
_TRY_EVENTS = frozenset({PAT1, PAT2})
_MISSED_TRY = "nicht verwandelt"

# The API kind for a legacy event's (kind, sub-kind). ``gameevents`` already
# owns the name -> kind table (``LEGACY_EVENTS``), so the liveticker derives its
# types from it instead of repeating the names: a new name that reuses an
# existing kind reaches the ticker without a second edit.
EVENT_TYPE_BY_LEGACY_KIND = {
    ("score", "touchdown"): "touchdown",
    ("score", "pat1"): "extra_point",
    ("score", "pat2"): "extra_point",
    ("score", "overtime"): "overtime_score",
    ("score", "safety"): "safety",
    ("possession", "turnover"): "turnover",
    ("possession", "interception"): "interception",
    ("series", "first_down"): "first_down",
    ("penalty", None): "penalty",
    ("time", "clock"): "clock",
    ("timeout", None): "timeout",
    ("period", "start"): "period_start",
    ("period", "half_time"): "period_half",
    ("period", "end"): "period_end",
}

# Names the legacy scorecard writer never posts: the v2 scorecard logs these
# directly, so ``LEGACY_EVENTS`` cannot describe them. They stay explicit here
# rather than being folded into ``other``.
LIVETICKER_EVENT_TYPES = {
    PASS: "pass",
    PASS_INCOMPLETE: "pass_incomplete",
    RUN: "run",
    SACK: "sack",
    CHALLENGE: "challenge",
    FIELD_POSITION: "field_position",
    OVERTIME_START: "period_overtime",
}

# Stable machine-readable tick kinds. The value is derived from the stored
# TeamLog event name, never from the rendered text (which the serializer may
# still localise). A kind the API does not know is ``other``.
EVENT_TYPE_BY_NAME = {
    name: EVENT_TYPE_BY_LEGACY_KIND.get((spec.type, spec.code), "other")
    for name, spec in LEGACY_EVENTS.items()
}
EVENT_TYPE_BY_NAME.update(LIVETICKER_EVENT_TYPES)


class TeamlogSerializer(Serializer):
    EVENT = "event"
    PLAYER = "player"
    # F7 (#3203): the player's last name, attached by the service only for a
    # league season that opted in. It is not a database column, so it is not in
    # ALL_VALUE_FIELDS and never reaches a payload from a row alone.
    PLAYER_NAME = "player_name"
    INPUT = "input"
    VALUE = "value"
    CREATED_TIME = "created_time"
    TEAM_NAME = "team__name"
    ALL_VALUE_FIELDS = [EVENT, PLAYER, INPUT, VALUE, CREATED_TIME, TEAM_NAME]

    text = SerializerMethodField()
    type = SerializerMethodField()
    team = SerializerMethodField()
    time = SerializerMethodField()
    value = SerializerMethodField()

    def __init__(self, home_team, ref_now=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.home_team = home_team
        self.ref_now = ref_now

    @staticmethod
    def _missed_try_text(obj: dict):
        """The miss detail of a conversion row, or ``None`` for a converted one.

        The write contract: a missed try stores ``value`` 0 and an input that
        starts with ``nicht verwandelt``. A legacy row (value 0, no input) is a
        miss too; an older row that kept its detail without the prefix still
        gets the prefix, so the ticker never shows a bare detail for a miss.
        """
        if obj.get(TeamlogSerializer.EVENT) not in _TRY_EVENTS:
            return None
        detail = (obj.get(TeamlogSerializer.INPUT) or "").strip()
        # The stored prefix is data and stays German; only the rendered label
        # is translated (the de catalog repeats it).
        label = gettext("nicht verwandelt")
        if obj.get(TeamlogSerializer.VALUE) != 0 and not detail.startswith(_MISSED_TRY):
            return None
        if detail == "":
            return label
        if detail.startswith(_MISSED_TRY):
            return label + detail[len(_MISSED_TRY) :]
        return f"{label} · {detail}"

    def get_type(self, obj: dict):
        return EVENT_TYPE_BY_NAME.get(obj[self.EVENT], "other")

    def get_text(self, obj: dict):
        text = obj[self.EVENT]
        if obj[self.PLAYER] is not None:
            jersey = f"#{obj[self.PLAYER]}"
            # Only the service sets a name, and only when the league season
            # opted in; a missing name keeps the payload at the number.
            name = (obj.get(self.PLAYER_NAME) or "").strip()
            text = f"{text}: {jersey} {name}" if name else f"{text}: {jersey}"
        missed = self._missed_try_text(obj)
        if missed is not None:
            # No ": -" placeholder for a missing jersey: the miss itself is the
            # story. Converted tries keep their slot.
            return f"{text} - {missed}"
        if obj[self.PLAYER] is None and obj[self.EVENT] in _TRY_EVENTS:
            text = f"{text}: -"
        if obj[self.EVENT] in _EVENTS_WITH_INPUT and obj[self.INPUT]:
            text = f"{text} - {obj[self.INPUT]}"
        if TURNOVER == obj[self.EVENT]:
            text = gettext("Ballabgabe")
        return text

    def get_team(self, obj: dict):
        team_name = obj[self.TEAM_NAME]
        if team_name is None or obj[self.EVENT] == CLOCK:
            return None
        if team_name == self.home_team:
            return "home"
        return "away"

    def get_time(self, obj: dict):
        # created_time is the UTC instant of the tick, emitted as a
        # self-describing UTC ISO timestamp.
        return utc_time_as_iso(obj[self.CREATED_TIME], ref_now=self.ref_now)

    def get_value(self, obj: dict):
        return obj[self.VALUE]


class LivetickerSerializer(Serializer):
    GAME_STARTED = "gameStarted"
    SCHEDULED = "scheduled"
    SCHEDULED_DATE = "scheduled_date"
    TICK_COUNT = "tick_count"
    ID = "id"
    ID_HOME = "id_home"
    ID_AWAY = "id_away"
    NAME_HOME = "name_home"
    FULL_NAME_HOME = "full_name_home"
    NAME_AWAY = "name_away"
    FULL_NAME_AWAY = "full_name_away"
    # Fan-facing resolved label, filled by the service from the shared
    # hierarchy (#3267); internal to the query, not an output key itself.
    FAN_NAME_HOME = "fan_name_home"
    FAN_NAME_AWAY = "fan_name_away"
    # Former names shown as a "formerly …" hint in current views (#3266);
    # filled by the service after the game query.
    FORMERLY_HOME = "formerly_home"
    FORMERLY_AWAY = "formerly_away"
    RAW_DISPLAY_HOME = "raw_display_home"
    RAW_DISPLAY_AWAY = "raw_display_away"
    IS_SG_HOME = "is_sg_home"
    IS_SG_AWAY = "is_sg_away"
    CLUB_HOME = "club_home"
    CLUB_AWAY = "club_away"
    CLUB_DISPLAY_HOME = "club_display_home"
    CLUB_DISPLAY_AWAY = "club_display_away"
    CLUB_NAME_HOME = "club_name_home"
    CLUB_NAME_AWAY = "club_name_away"
    CATEGORY_HOME = "category_home"
    CATEGORY_AWAY = "category_away"
    SCORE_HOME = "score_home"
    SCORE_AWAY = "score_away"
    IN_POSSESSION = "in_possession"
    TEAMLOG = "teamlog"
    GAMEDAY = "gameday"
    GAMEDAY_NAME = "gameday_name"
    GAMEDAY_ADDRESS = "gameday_address"
    GAMEDAY_NOTICE_KIND = "gameday_notice_kind"
    GAMEDAY_NOTICE_MESSAGE = "gameday_notice_message"
    LEAGUE_NAME = "league_name"
    FIELD = "field"
    STAGE = "stage"
    LOGO_HOME = "logo_home"
    LOGO_AWAY = "logo_away"
    CLUB_LOGO_HOME = "club_logo_home"
    CLUB_LOGO_AWAY = "club_logo_away"
    FH_HOME = "fh_home"
    SH_HOME = "sh_home"
    FH_AWAY = "fh_away"
    SH_AWAY = "sh_away"
    # Not part of the payload: F7's league-season config lookup needs the pair,
    # and it rides the same single game query instead of a second one.
    LEAGUE_ID = "gameday__league_id"
    SEASON_ID = "gameday__season_id"
    INTERNAL_VALUE_FIELDS = [
        LEAGUE_ID,
        SEASON_ID,
        RAW_DISPLAY_HOME,
        RAW_DISPLAY_AWAY,
        IS_SG_HOME,
        IS_SG_AWAY,
        CLUB_HOME,
        CLUB_AWAY,
        CLUB_DISPLAY_HOME,
        CLUB_DISPLAY_AWAY,
        CLUB_NAME_HOME,
        CLUB_NAME_AWAY,
        CLUB_LOGO_HOME,
        CLUB_LOGO_AWAY,
        CATEGORY_HOME,
        CATEGORY_AWAY,
    ]
    ALL_VALUE_FIELDS = [
        "status",
        "standing",
        ID_HOME,
        ID_AWAY,
        NAME_HOME,
        NAME_AWAY,
        SCORE_HOME,
        SCORE_AWAY,
        IN_POSSESSION,
        ID,
        FULL_NAME_HOME,
        FULL_NAME_AWAY,
        SCHEDULED,
        SCHEDULED_DATE,
        TICK_COUNT,
        GAME_STARTED,
        GAMEDAY,
        GAMEDAY_NAME,
        GAMEDAY_ADDRESS,
        GAMEDAY_NOTICE_KIND,
        GAMEDAY_NOTICE_MESSAGE,
        LEAGUE_NAME,
        FIELD,
        STAGE,
        LOGO_HOME,
        LOGO_AWAY,
        FH_HOME,
        SH_HOME,
        FH_AWAY,
        SH_AWAY,
    ]

    gameId = IntegerField(source=ID)
    status = CharField()
    standing = CharField()
    stage = CharField()
    field = IntegerField()
    league = SerializerMethodField()
    gameday = SerializerMethodField()
    time = SerializerMethodField(source=GAME_STARTED)
    scheduled_at = SerializerMethodField()
    tick_count = IntegerField()
    home = SerializerMethodField()
    away = SerializerMethodField()
    ticks = SerializerMethodField()

    def __init__(self, ref_now=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.ref_now = ref_now

    def get_ticks(self, obj: dict):
        return TeamlogSerializer(
            instance=obj[self.TEAMLOG],
            home_team=obj[self.NAME_HOME],
            ref_now=self.ref_now,
            many=True,
        ).data

    def get_scheduled_at(self, obj: dict):
        date = obj.get(self.SCHEDULED_DATE)
        scheduled = obj.get(self.SCHEDULED)
        if date is None or scheduled is None:
            return None
        scheduled_time = (
            scheduled.time() if isinstance(scheduled, datetime) else scheduled
        )
        aware = timezone.make_aware(
            datetime.combine(date, scheduled_time), timezone.get_current_timezone()
        )
        return aware.isoformat()

    def get_time(self, obj: dict):
        if obj.get(self.GAME_STARTED) is None:
            # scheduled is human-entered local wall-clock time; display as-is.
            return obj[self.SCHEDULED].strftime("%H:%M")
        return utc_time_as_iso(obj[self.GAME_STARTED], ref_now=self.ref_now)

    def get_league(self, obj: dict):
        return obj[self.LEAGUE_NAME]

    def get_gameday(self, obj: dict):
        notice = None
        if obj[self.GAMEDAY_NOTICE_KIND] and obj[self.GAMEDAY_NOTICE_MESSAGE]:
            # F5.2: the public notice of the gameday; a draft gameday never
            # reaches this serializer (hide_drafts), so it cannot leak here.
            # An empty message is no notice (a direct DB write can create one;
            # an empty banner/alert would help nobody).
            notice = {
                "kind": obj[self.GAMEDAY_NOTICE_KIND],
                "message": obj[self.GAMEDAY_NOTICE_MESSAGE],
            }
        return {
            "id": obj[self.GAMEDAY],
            "name": obj[self.GAMEDAY_NAME],
            "address": obj[self.GAMEDAY_ADDRESS],
            "notice": notice,
        }

    def get_home(self, obj: dict):
        return self._get_team_dict(
            team_id=obj[self.ID_HOME],
            full_team_name=obj[self.FULL_NAME_HOME],
            team_name=obj[self.NAME_HOME],
            display_name=obj.get(self.FAN_NAME_HOME),
            formerly=obj.get(self.FORMERLY_HOME, ""),
            score=obj[self.SCORE_HOME],
            in_possession=obj[self.IN_POSSESSION],
            logo=obj[self.LOGO_HOME],
            first_half=obj[self.FH_HOME],
            second_half=obj[self.SH_HOME],
        )

    def get_away(self, obj: dict):
        return self._get_team_dict(
            team_id=obj[self.ID_AWAY],
            full_team_name=obj[self.FULL_NAME_AWAY],
            team_name=obj[self.NAME_AWAY],
            display_name=obj.get(self.FAN_NAME_AWAY),
            formerly=obj.get(self.FORMERLY_AWAY, ""),
            score=obj[self.SCORE_AWAY],
            in_possession=obj[self.IN_POSSESSION],
            logo=obj[self.LOGO_AWAY],
            first_half=obj[self.FH_AWAY],
            second_half=obj[self.SH_AWAY],
        )

    # noinspection PyMethodMayBeStatic
    def _get_team_dict(
        self,
        team_id,
        full_team_name,
        team_name: str,
        display_name: str | None,
        score: int,
        in_possession: str,
        logo: str | None,
        first_half: int | None,
        second_half: int | None,
        formerly: str = "",
    ):
        logo_url = None
        if logo:
            logo_url = f"{settings.MEDIA_URL}{logo}"
        payload = {
            # Stable team id: the follow/calendar UI needs to address a team,
            # and names are neither unique nor stable enough.
            "id": team_id,
            # ``name`` is the team's short name (Team.name, e.g. "Wall");
            # ``full_name`` keeps the long description for clients that want
            # the former display string. ``display_name`` is the resolved
            # fan-facing hierarchy label (#3267).
            "name": team_name,
            "full_name": full_team_name,
            "display_name": display_name or team_name,
            "score": score,
            "isInPossession": team_name == in_possession,
            "logo": logo_url,
            "fh": first_half,
            "sh": second_half,
        }
        if formerly:
            payload["formerly"] = formerly
        return payload


# --- fan push subscriptions (F2.1) ------------------------------------------

#: One device follows at most this many teams; a fan follows a handful, and
#: the cap keeps a subscription row bounded.
MAX_PUSH_TEAMS = 50

# Expected decoded sizes of the Web Push keys (RFC 8291): an uncompressed
# P-256 public key is 65 bytes, the shared auth secret 16.
P256DH_BYTES = 65
AUTH_BYTES = 16


def _validate_push_key(value, expected_bytes, field):
    """Validate a base64url Web Push key by its decoded size, not its spelling."""
    padded = value + "=" * (-len(value) % 4)
    try:
        raw = base64.urlsafe_b64decode(padded.encode("ascii"))
    except (binascii.Error, UnicodeEncodeError):
        raise ValidationError(
            gettext("%(field)s must be base64url encoded.") % {"field": field}
        )
    if len(raw) != expected_bytes:
        raise ValidationError(
            gettext("%(field)s must decode to %(bytes)s bytes.")
            % {"field": field, "bytes": expected_bytes}
        )
    return value


def placeholder_team_names(teams):
    """Names of teams no competition rosters -- schedule-template placeholders.

    The model has no placeholder marker; ``SeasonLeagueTeam`` is the app's
    roster of real club teams, so a team outside every roster is a template
    artifact (``Gewinner HF1``, ``P3 Gruppe 1``). Documented limitation: a real
    team that is not rostered yet is rejected too, until it is assigned.
    """
    registered = set(
        SeasonLeagueTeam.objects.filter(teams__in=teams).values_list(
            "teams__id", flat=True
        )
    )
    return sorted(team.name for team in teams if team.pk not in registered)


class PushKeysSerializer(Serializer):
    p256dh = CharField(max_length=255)
    auth = CharField(max_length=255)

    def validate_p256dh(self, value):
        return _validate_push_key(value, P256DH_BYTES, "p256dh")

    def validate_auth(self, value):
        return _validate_push_key(value, AUTH_BYTES, "auth")


class PushPreferencesSerializer(Serializer):
    kickoff = BooleanField(required=False, default=True)
    touchdown = BooleanField(required=False, default=True)
    final = BooleanField(required=False, default=True)


class PushSubscriptionSerializer(Serializer):
    """The subscribe body: endpoint, keys, followed teams and switches."""

    endpoint = CharField(max_length=1000)
    keys = PushKeysSerializer()
    team_ids = ListField(
        child=IntegerField(), required=False, default=list, max_length=MAX_PUSH_TEAMS
    )
    preferences = PushPreferencesSerializer(required=False, default=dict)

    def validate_endpoint(self, value):
        return validate_push_endpoint(value)

    def validate_team_ids(self, value):
        wanted = sorted(set(value))
        teams = list(Team.objects.filter(pk__in=wanted))
        if len(teams) != len(wanted):
            found = {team.pk for team in teams}
            raise ValidationError(f"unknown team ids: {sorted(set(wanted) - found)}")
        placeholders = placeholder_team_names(teams)
        if placeholders:
            raise ValidationError(
                gettext("placeholder teams cannot be followed: %(teams)s")
                % {"teams": ", ".join(placeholders)}
            )
        return wanted


class PushUnsubscribeSerializer(Serializer):
    endpoint = CharField(max_length=1000)


class PushConfigSerializer(Serializer):
    """GET payload of the push config endpoint."""

    enabled = BooleanField()
    vapid_public_key = CharField()


class PushPreferencesStateSerializer(Serializer):
    kickoff = BooleanField()
    touchdown = BooleanField()
    final = BooleanField()


class PushSubscriptionStateSerializer(Serializer):
    """The stored state the upsert echoes; never the endpoint's keys."""

    id = UUIDField()
    team_ids = ListField(child=IntegerField())
    preferences = PushPreferencesStateSerializer()
