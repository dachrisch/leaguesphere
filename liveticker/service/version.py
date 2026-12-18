"""Data version for a liveticker selection.

The JSON endpoint's ETag and the SSE broadcaster both need to answer the same
question -- "did the payload for this selection change?" -- from the same
aggregates. Keeping one function means a new column or projection cursor can
never be added to one answer and forgotten in the other.
"""

from django.db.models import Count, Max, Min, Sum

from gameevents.models import GameState
from gamedays.models import Gameday, Gameresult, Gameinfo, TeamLog
from gamedays.service import league_table_hooks
from core.etag import build_etag
from liveticker.service.liveticker_service import resolve_gameday_ids


def liveticker_version(etag_data, league, gameday_ids):
    """Return ``(version, resolved_gameday_ids)`` for one selection.

    The payload changes whenever a game result is written or edited (score
    updates patch existing rows in place, so value sums are included) or a
    new tick (TeamLog event) arrives. Query parameters and the resolved
    gameday identifiers are part of the key because league/gameday filters
    change the response body.

    Everything is scoped to the games this selection can return. A row-by-row
    scan of every ``Gameinfo`` in the database made every poll read the whole
    table; one aggregate per model stays flat regardless of how many other
    gamedays or seasons exist. ``Gameinfo.updated_at`` covers the editable
    fields (kickoff, field, status, possession, halbzeit): saves go through
    ``BumpUpdatedAtOnSaveMixin`` and every ``QuerySet.update`` call site stamps
    it explicitly. Max/min/sum over ``scheduled``/``field`` additionally cover
    an older writer that skipped that stamp.

    The event path is permanent, so the score also comes from ``GameState``:
    the version includes the projection's cursor. An event that writes no
    ``TeamLog`` row (a plain possession change) would otherwise answer a stale
    ``304`` and the widget would keep the old state.

    The gameday envelope is payload too: its public notice (F5.2), name and
    address. A notice save bumps ``Gameday.updated_at``
    (``gamedays.service.gameday_notice.save_notice``) without touching a game
    row, and a cancelled gameday may see no game event at all -- without this
    a conditional poll would keep answering ``304`` and fans would never see
    the Absage. The notice's own count and ``updated_at`` cover a direct DB
    write or a delete that skipped the service.
    """
    gameday_ids = resolve_gameday_ids(gameday_ids, league)
    games = Gameinfo.objects.filter(gameday_id__in=gameday_ids).aggregate(
        count=Count("pk"),
        latest_update=Max("updated_at"),
        scheduled_max=Max("scheduled"),
        scheduled_min=Min("scheduled"),
        field_sum=Sum("field"),
        field_max=Max("field"),
    )
    results = Gameresult.objects.filter(gameinfo__gameday_id__in=gameday_ids).aggregate(
        count=Count("pk"),
        latest=Max("pk"),
        sum_fh=Sum("fh"),
        sum_sh=Sum("sh"),
    )
    ticks = TeamLog.objects.filter(gameinfo__gameday_id__in=gameday_ids).aggregate(
        count=Count("pk"), latest=Max("pk"), sum_value=Sum("value")
    )
    parts = [
        etag_data,
        ",".join(str(gameday_id) for gameday_id in sorted(gameday_ids)),
        games["count"],
        games["latest_update"],
        games["scheduled_max"],
        games["scheduled_min"],
        games["field_sum"],
        games["field_max"],
        results["count"],
        results["latest"],
        results["sum_fh"],
        results["sum_sh"],
        ticks["count"],
        ticks["latest"],
        ticks["sum_value"],
    ]
    # The event path is permanent: last_seq is the projection cursor, and the
    # score/period sums cover a rebuild that repairs a drifted state without
    # adding an event.
    projection = GameState.objects.filter(game__gameday_id__in=gameday_ids).aggregate(
        count=Count("pk"),
        latest_seq=Max("last_seq"),
        sum_home=Sum("score_home"),
        sum_away=Sum("score_away"),
        latest_updated=Max("updated_at"),
    )
    parts += [
        projection["count"],
        projection["latest_seq"],
        projection["sum_home"],
        projection["sum_away"],
        projection["latest_updated"],
    ]
    if ticks["count"]:
        # F7 (#3203): a tick's text carries the player's name only when its
        # league season opted in, so flipping that switch changes the payload
        # without touching a game or tick row. Only read when a tick exists:
        # with none the switch cannot change anything, and the aggregates
        # above already move when the first tick arrives.
        pairs = set(
            Gameday.objects.filter(pk__in=gameday_ids).values_list(
                "league_id", "season_id"
            )
        )
        configs = (
            league_table_hooks.league_season_configs_for_pairs(sorted(pairs))
            if pairs
            else []
        )
        parts.append(
            ",".join(
                f"{config.league_id}:{config.season_id}:"
                f"{int(config.show_player_names_in_liveticker)}"
                for config in configs
            )
        )
    # One aggregate covers the gameday envelope and its notice: a notice save
    # bumps Gameday.updated_at, while notice_count/notice_latest also catch a
    # direct notice write or delete.
    gamedays = Gameday.objects.filter(pk__in=gameday_ids).aggregate(
        count=Count("pk"),
        latest_update=Max("updated_at"),
        notice_count=Count("notice"),
        notice_latest=Max("notice__updated_at"),
    )
    parts += [
        gamedays["count"],
        gamedays["latest_update"],
        gamedays["notice_count"],
        gamedays["notice_latest"],
    ]
    return build_etag(*parts), gameday_ids
