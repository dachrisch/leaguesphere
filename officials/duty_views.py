"""The list of duties ("Alle Einsätze"), re-exported by ``officials.views``.

The grouping, order and search are in ``officials.service.duty_list``.
"""

import re
from datetime import datetime, time, timedelta
from types import SimpleNamespace
from urllib.parse import urlencode

from django.core.paginator import Paginator
from django.db.models import OuterRef, Q, Subquery
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.decorators.cache import cache_page

from gamedays.models import GameOfficial, Gameresult, Team
from gamedays.permissions import authz_actor
from gamedays.service.draft_visibility import hide_drafts
from officials.api.serializers import GameOfficialAllInfoSerializer
from officials.constants import MOODLE_REMEMBER_COOKIE
from officials.identity import moodle_official_id
from officials.list_cache import _game_officials_list_cache_prefix
from officials.models import Official
from officials.selfservice import (
    ADD_ASSIGNMENT_URL_NAME,
    CLAIM_URL_NAME,
    UNASSIGN_URL_NAME,
    acting_official_id,
    can_take_over_typed_name,
    name_matches_official,
    restore_moodle_session,
    selfservice_banner_context,
    set_remember_cookie,
)
from officials.selfservice.policy import is_officials_staff
from officials.service.duty_list import (
    DISPLAY_FIELDS,
    FIELD,
    GAMEDAYS_PER_PAGE,
    LEAGUE_NAME,
    OFFICIAL_TEAM,
    SCHEDULED,
    SEARCH_MAX_LENGTH,
    SEARCH_MIN_LENGTH,
    duties_by_person,
    gameday_entries,
    group_duties,
    search_duties,
    search_term,
)
from officials.service.name_masking import GameRef, reveal_rows

# Short, because only crew and gameday saves drop the stored page: kick-off
# times, fields and pairings change without either.
GAME_OFFICIALS_LIST_CACHE_SECONDS = 60 * 5
LEAGUE_ID_C = "gameinfo__gameday__league_id"
# The public list is stored per address, so only a bounded set of them is:
# anything else (a search, an invented page or parameter) is rendered anew.
_STORED_PARAMETERS = {"page": r"[1-9][0-9]?", "open": "1", "mine": "1"}


def _may_cache_list(query) -> bool:
    return all(
        name in _STORED_PARAMETERS
        and len(values) == 1
        and re.fullmatch(_STORED_PARAMETERS[name], values[0])
        for name, values in query.lists()
    )


def _cache_seconds() -> int:
    """The page's lifetime here and in browsers: over at midnight, because the
    page tells today and later from the past."""
    now = timezone.localtime()
    midnight = datetime.combine(
        now.date() + timedelta(days=1), time.min, tzinfo=now.tzinfo
    )
    left = int((midnight - now).total_seconds())
    return min(GAME_OFFICIALS_LIST_CACHE_SECONDS, max(left, 1))


def _revealed_rows(actor, raw_rows, team_name, is_staff) -> dict:
    """Which list rows show the official's name (R3-7): per game, decided by
    ``name_masking.reveal_rows``. Legacy: staff, or the shared account of the
    officiating team or of the official's team."""
    S = GameOfficialAllInfoSerializer
    by_id = {raw[S.ID_C]: raw for raw in raw_rows}
    games = {
        key: GameRef(
            game_id=raw[S.GAMEINFO_ID_C],
            gameday_id=raw[S.GAMEDAY_ID_C],
            gameday_date=raw[S.GAMEDAY_DATE_C],
            league_id=raw[LEAGUE_ID_C],
            officiating_team_id=raw[S.GAMEINFO_OFFICIALS_ID_C],
        )
        for key, raw in by_id.items()
    }

    def legacy(key) -> bool:
        raw = by_id[key]
        return (
            is_staff
            or team_name == raw[S.GAMEINFO_OFFICIALS_TEAM_NAME_C]
            or team_name == raw[S.OFFICIAL_TEAM_NAME_C]
        )

    return reveal_rows(actor, games, legacy)


class GameOfficialListView(View):
    """Every game official of a season (or a team) by gameday and game, with
    the self-service actions. A page holds whole gamedays
    (``officials.service.duty_list``).

    Public read (D3): names are masked per game unless the visitor reads that
    game's officials unmasked (``officials.service.name_masking``, R3-7). It
    restores the visitor's own remember-me session, as every self-service
    page does, and writes nothing else.
    """

    public_read = True
    template_name = "officials/game_officials_list.html"

    def get(self, request, **kwargs):
        # Only the logged-out page may come from the shared cache. Everything
        # with a session (staff, Moodle official, team account) or a
        # remember-me cookie is rendered per visitor, so one visitor's
        # banner/buttons can never be stored and served to another.
        if (
            request.user.is_authenticated
            or acting_official_id(request)
            or request.COOKIES.get(MOODLE_REMEMBER_COOKIE)
            or not _may_cache_list(request.GET)
        ):
            return self._render(request, **kwargs)
        return cache_page(
            _cache_seconds(),
            key_prefix=f"{_game_officials_list_cache_prefix()}-{timezone.localdate()}",
        )(self._render)(request, **kwargs)

    def _render(self, request, **kwargs):
        restored = restore_moodle_session(request)
        # R2-2: only a Moodle sign-in slides the session; an account acting
        # through its Official.user link keeps its Django session expiry.
        if restored.official_id is not None and moodle_official_id(request):
            # Sliding ~2h session on the self-service pages.
            request.session.set_expiry(7200)
            request.session.modified = True
        year = int(kwargs.get("season", datetime.today().year))
        team_id = kwargs.get("pk")
        team = get_object_or_404(Team, pk=team_id).description if team_id else None
        all_duties = self._duties_of(team_id)
        years = all_duties.values_list(
            "gameinfo__gameday__date__year", flat=True
        ).distinct()
        # a draft gameday is a 404 for this reader: do not list or link it
        duties = hide_drafts(
            all_duties.filter(gameinfo__gameday__date__year=year).exclude(
                position="Scorecard Judge"
            ),
            authz_actor(request),
            "gameinfo__gameday__",
        )
        acting = acting_official_id(request)
        acting_official = (
            Official.objects.filter(pk=acting).first() if acting is not None else None
        )
        # The canonical /einsaetze/meine/ route passes mine=True as a URL
        # kwarg; ?mine=1 stays supported for existing links/bookmarks. Both
        # only apply to someone with an acting Moodle official.
        mine = (
            kwargs.get("mine", False) or request.GET.get("mine") == "1"
        ) and acting_official is not None
        if mine:
            duties = self._own_duties(duties, acting_official)
        # The canonical /einsaetze/offen/ route passes open=True as a URL
        # kwarg; ?open=1 stays supported for existing links/bookmarks. Like
        # the mine filter, it intersects with the other filter above, so the
        # composable query-param form (?mine=1&open=1) keeps working.
        open_filter = bool(kwargs.get("open")) or request.GET.get("open") == "1"
        query = search_term(request.GET.get("q"))
        searched = len(query) >= SEARCH_MIN_LENGTH
        if searched:
            duties = search_duties(
                duties,
                query,
                self._readable_people(request, duties, query, acting_official),
            )

        entries = gameday_entries(duties, timezone.localdate())
        open_count = sum(entry.open for entry in entries)
        duty_count = sum(entry.duties for entry in entries)
        if open_filter:
            duties = duties.filter(official__isnull=True)
            entries = [entry for entry in entries if entry.open]
            duty_count = open_count
        page = Paginator(entries, GAMEDAYS_PER_PAGE).get_page(request.GET.get("page"))
        rows = self._rows_with_flags(
            duties.filter(gameinfo__gameday__in=[entry.id for entry in page]).annotate(
                home=self._get_subquery(is_home=True),
                away=self._get_subquery(is_home=False),
            ),
            team_name=request.user.username,
            is_staff=request.user.is_staff,
            # claim/unassign actions: the self-service gate's answer (R3-6)
            acts_for_others=is_officials_staff(request),
            acting_official=acting_official,
            actor=authz_actor(request),
        )
        # A narrowed list is all unfolded, and a claim may take the line out of it.
        narrowed = bool(team_id or mine or open_filter or searched)
        context = {
            "season": year,
            "team": team,
            "team_id": team_id,
            "years": sorted(years, reverse=True),
            "pk": team_id,
            "object_list": rows,
            "sections": group_duties(
                page,
                rows,
                expand_all=narrowed,
            ),
            "narrowed": narrowed,
            "open_count": open_count,
            "duty_count": duty_count,
            "query": query,
            "searched": searched,
            "search_min_length": SEARCH_MIN_LENGTH,
            "search_max_length": SEARCH_MAX_LENGTH,
            "mine_filter": mine,
            "open_filter": open_filter,
            "claim_url_name": CLAIM_URL_NAME,
            "add_assignment_url": reverse(ADD_ASSIGNMENT_URL_NAME),
            "unassign_url_name": UNASSIGN_URL_NAME,
            "page_obj": page,
            "page_numbers": page.paginator.get_elided_page_range(
                page.number, on_each_side=1, on_ends=1
            ),
        }
        context.update(
            self._links(
                year,
                team_id,
                mine=mine,
                open_filter=open_filter,
                term=query if searched else "",
            )
        )
        context.update(selfservice_banner_context(request))
        response = render(request, self.template_name, context)
        if restored.cookie_value:
            set_remember_cookie(response, restored.cookie_value)
        return response

    @staticmethod
    def _duties_of(team_id):
        """Everybody's rows, or a team's: its officials' and the open ones of
        the games it officiates."""
        if not team_id:
            return GameOfficial.objects.all()
        return GameOfficial.objects.filter(
            Q(gameinfo__officials__pk=team_id, official=None)
            | Q(official__team__pk=team_id)
        )

    @staticmethod
    def _own_duties(duties, acting_official):
        # Own mapped rows plus unassigned rows whose typed name looks like
        # this official. The name match is a Python-side best effort (see
        # name_matches_official), so the SQL side only narrows by pk.
        matching_open_ids = [
            row.pk
            for row in duties.filter(official__isnull=True).only("pk", "name")
            if name_matches_official(row.name, acting_official)
        ]
        return duties.filter(
            Q(official_id=acting_official.pk) | Q(pk__in=matching_open_ids)
        )

    @staticmethod
    def _links(year, team_id, *, mine, open_filter, term) -> dict:
        """The page's own addresses. They stay on the season and team and
        combine: a link changes one of filters and search and keeps the rest."""
        from officials.urls import (
            OFFICIALS_GAME_OFFICIALS_APPEARANCE_FOR_TEAM_AND_YEAR,
            OFFICIALS_GAME_OFFICIALS_APPEARANCE_FOR_YEAR,
        )

        url_pattern = OFFICIALS_GAME_OFFICIALS_APPEARANCE_FOR_YEAR
        url_kwargs = {"season": year}
        if team_id:
            url_pattern = OFFICIALS_GAME_OFFICIALS_APPEARANCE_FOR_TEAM_AND_YEAR
            url_kwargs["pk"] = team_id
        list_url = reverse(url_pattern, kwargs=url_kwargs)

        def query_of(mine=mine, open=open_filter, q=term) -> str:
            chosen = {"mine": mine and "1", "open": open and "1", "q": q}
            return urlencode({name: value for name, value in chosen.items() if value})

        def url(**changes) -> str:
            query = query_of(**changes)
            return f"{list_url}?{query}" if query else list_url

        return {
            "url_pattern": url_pattern,
            "list_url": list_url,
            "all_url": url(mine=False, open=False),
            "mine_on_url": url(mine=True),
            "mine_off_url": url(mine=False),
            "open_on_url": url(open=True),
            "open_off_url": url(open=False),
            "search_off_url": url(q=""),
            # for the year and page links, which add their own part
            "year_query": query_of(),
        }

    @staticmethod
    def _readable_people(request, duties, term, acting_official) -> list:
        """The rows found by a person whose name this visitor reads unmasked."""
        if not request.user.is_authenticated and acting_official is None:
            return []
        S = GameOfficialAllInfoSerializer
        raw_rows = list(
            duties_by_person(duties, term).values(
                S.ID_C,
                S.OFFICIAL_ID_C,
                S.GAMEINFO_ID_C,
                S.GAMEDAY_ID_C,
                S.GAMEDAY_DATE_C,
                S.GAMEINFO_OFFICIALS_ID_C,
                S.GAMEINFO_OFFICIALS_TEAM_NAME_C,
                S.OFFICIAL_TEAM_NAME_C,
                LEAGUE_ID_C,
            )
        )
        revealed = _revealed_rows(
            authz_actor(request),
            raw_rows,
            request.user.username,
            request.user.is_staff,
        )
        own_id = acting_official.pk if acting_official is not None else None
        return [
            raw[S.ID_C]
            for raw in raw_rows
            # the own row shows its name, whatever the masking says
            if revealed[raw[S.ID_C]]
            or (own_id is not None and raw[S.OFFICIAL_ID_C] == own_id)
        ]

    @staticmethod
    def _rows_with_flags(
        game_officials_object_list,
        *,
        team_name,
        is_staff,
        acting_official,
        acts_for_others,
        actor,
    ):
        raw_rows = list(
            game_officials_object_list.values(
                *GameOfficialAllInfoSerializer.ALL_VALUE_FIELDS,
                *DISPLAY_FIELDS,
                LEAGUE_ID_C,
            )
        )
        revealed = _revealed_rows(actor, raw_rows, team_name, is_staff)
        rows = GameOfficialAllInfoSerializer(
            instance=raw_rows,
            revealed=revealed,
            many=True,
        ).data
        for raw, row in zip(raw_rows, rows):
            row["date"] = raw[GameOfficialAllInfoSerializer.GAMEDAY_DATE_C]
            row["scheduled"] = raw[SCHEDULED]
            row["field"] = raw[FIELD]
            row["league"] = raw[LEAGUE_NAME]
            row["is_vacant"] = not (row["official_id"] or (raw["name"] or "").strip())
            row_official_id = int(row["official_id"]) if row["official_id"] else None
            row["is_own_row"] = (
                acting_official is not None and row_official_id == acting_official.pk
            )
            # The person's team would help to guess a masked name.
            row["official_team"] = (
                raw[OFFICIAL_TEAM] if revealed[raw["id"]] or row["is_own_row"] else None
            )
            # The typed name, not the obfuscated display name: matching the
            # obfuscated one ("M****M****") could never equal a real name.
            row["is_own_open_row"] = (
                acting_official is not None
                and row_official_id is None
                and name_matches_official(raw["name"], acting_official)
            )
            # Claim/takeover links must match the write gate: a Moodle
            # official needs the full typed name on the row, mapped or not,
            # and a mapped row whose current owner already fits that name is
            # not offered for takeover. Using the tolerant name_matches_
            # official here would offer a button the write then refuses.
            current_owner = (
                SimpleNamespace(
                    first_name=raw.get("official__first_name"),
                    last_name=raw.get("official__last_name"),
                )
                if row_official_id is not None
                else None
            )
            row["can_reclaim"] = acts_for_others or (
                acting_official is not None
                and can_take_over_typed_name(
                    raw["name"], acting_official, current_owner
                )
            )
            if row["is_own_row"]:
                # The visitor's own row shows the name; every other row keeps
                # the obfuscated form.
                row["name"] = (
                    f"{row['official_first_name']} {row['official_last_name']}"
                )
        return rows

    # noinspection PyMethodMayBeStatic
    def _get_subquery(self, is_home: bool):
        return Subquery(
            Gameresult.objects.filter(
                gameinfo=OuterRef("gameinfo"), isHome=is_home
            ).values("team__description")[:1]
        )
