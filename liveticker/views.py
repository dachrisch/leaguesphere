import hashlib
import json
import os
from functools import lru_cache
from importlib import metadata
from urllib.parse import urlparse

from django.conf import settings
from django.contrib.staticfiles import finders
from django.core.exceptions import ImproperlyConfigured
from django.http import (
    Http404,
    HttpResponse,
    HttpResponsePermanentRedirect,
    HttpResponseRedirect,
    JsonResponse,
)
from django.template import engines
from django.templatetags.static import static
from django.urls import reverse
from django.utils.cache import patch_cache_control
from django.views.decorators.http import condition, require_safe
from django.views.generic import TemplateView, View

from gameday_designer.service.swiss_tournament_service import (
    SwissTournamentError,
    SwissTournamentService,
)
from gamedays.models import Gameinfo, Gameday
from gamedays.service.draft_visibility import hide_drafts
from liveticker.constants import (
    LIVETICKER_V2_GAMEDAY,
    LIVETICKER_V2_GAME,
    LIVETICKER_V2_HOME,
    LIVETICKER_V2_RESULT_CARD,
)
from liveticker.service.calendar import (
    build_calendar,
    calendar_games,
    calendar_name,
    calendar_state,
)
from liveticker.service.result_card import (
    card_from_game,
    render_result_card,
    result_card_state,
)


@require_safe
def liveticker_status(request):
    """The site header's ticker state (``LIVE`` / ``heute`` / ``Liveticker``).

    Public on purpose: the ticker is anonymous, and the response holds no
    user-specific data. The client only swaps label, target and state.
    """
    # Imported inside the view: ``today_status`` imports ``liveticker.urls``,
    # which imports this module, so a module-level import would close a cycle.
    from liveticker.service.today_status import CACHE_SECONDS, nav_status

    response = JsonResponse(nav_status())
    # The header polls every 60 s; the same 30 s as the resolver cache keeps a
    # poll burst at one query per window.
    patch_cache_control(response, max_age=CACHE_SECONDS)
    return response


def _first_int(value):
    """First number of a comma separated query value, or ``None``.

    The API accepts ``gameday=1,2``; the page description only needs one name,
    so it takes the first one it can parse and otherwise stays generic.
    """
    for part in (value or "").split(","):
        try:
            return int(part)
        except ValueError:
            continue
    return None


class LivetickerView(TemplateView):
    """The legacy JavaScript app, kept as a fallback until it is removed."""

    template_name = "liveticker/index.html"


class LivetickerHomeView(View):
    """``/liveticker/``: the v2 ticker, or the legacy app with the flag off.

    The redirect is temporary (302) so that switching the flag off rolls back
    at once instead of fighting cached redirects. The query travels along; v2
    maps the old ``?gameday=``/``?game=`` links to its path URLs itself.
    """

    public_read = True

    def get(self, request):
        if not settings.LIVETICKER_V2_ENABLED:
            return LivetickerView.as_view()(request)
        url = reverse(LIVETICKER_V2_HOME)
        query = request.META.get("QUERY_STRING", "")
        return HttpResponseRedirect(f"{url}?{query}" if query else url)


class LivetickerV2View(TemplateView):
    """The TypeScript ticker; it replaced the legacy JavaScript app.

    The v2 app lives at path URLs so a shared link is self-contained:

    * ``/liveticker/v2/`` -- today's gamedays
    * ``/liveticker/v2/gameday/<id>/`` -- one gameday
    * ``/liveticker/v2/gameday/<id>/game/<id>/`` -- that game selected

    It is also the installable PWA (manifest and service worker under
    ``/liveticker/v2/``) and hosts the fan features: push follow and
    preferences, the gameday notice banner, the shareable result card and
    the calendar subscription links. The bare ticker URL redirects here; the
    legacy app is kept at ``/liveticker/v1/`` until it is removed.

    The old query URLs (``?gameday=...&game=...``) are still in the wild, so
    they answer with a permanent redirect to the path form instead of
    rendering a second variant of the page.
    """

    template_name = "liveticker/v2.html"

    # Only these parameters ever addressed the v2 app; anything else (such as
    # the site-wide ``isExtern``) must not trigger a redirect.
    LEGACY_QUERY_KEYS = ("league", "gameday", "game", "all")

    def get(self, request, *args, **kwargs):
        redirect = self._legacy_redirect(request)
        if redirect is not None:
            return redirect
        return super().get(request, *args, **kwargs)

    def _legacy_redirect(self, request):
        params = request.GET
        if not any(key in params for key in self.LEGACY_QUERY_KEYS):
            return None

        game_id = _first_int(params.get("game"))
        if game_id is not None:
            # The game is the source of truth for its gameday, even when the
            # old link carried a different one.
            gameday_id = (
                hide_drafts(
                    Gameinfo.objects.filter(pk=game_id), request.user, "gameday__"
                )
                .values_list("gameday_id", flat=True)
                .first()
            )
            if gameday_id is None:
                raise Http404
            return HttpResponsePermanentRedirect(
                reverse(
                    LIVETICKER_V2_GAME,
                    kwargs={"gameday_id": gameday_id, "game_id": game_id},
                )
            )

        gameday_id = _first_int(params.get("gameday"))
        if gameday_id is not None:
            if not hide_drafts(
                Gameday.objects.filter(pk=gameday_id), request.user
            ).exists():
                raise Http404
            return HttpResponsePermanentRedirect(
                reverse(LIVETICKER_V2_GAMEDAY, kwargs={"gameday_id": gameday_id})
            )

        # League scoping is gone with the path scheme: a league without a
        # gameday is just "today's ticker".
        return HttpResponsePermanentRedirect(reverse(LIVETICKER_V2_HOME))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        gameday_id = kwargs.get("gameday_id")
        game_id = kwargs.get("game_id")

        gameday = None
        if gameday_id is not None:
            gameday = (
                hide_drafts(Gameday.objects.filter(pk=gameday_id), self.request.user)
                .only("name")
                .first()
            )
            if gameday is None:
                raise Http404

        if game_id is not None:
            # A game page must name a public game of *this* gameday: the
            # ticker API hides draft games, so the page and its OG card do too.
            belongs = (
                hide_drafts(
                    Gameinfo.objects.filter(pk=game_id, gameday_id=gameday_id),
                    self.request.user,
                    "gameday__",
                )
                .exclude(status=Gameinfo.STATUS_DRAFT)
                .exists()
            )
            if not belongs:
                raise Http404

        context["title"] = "Liveticker"
        # Empty strings render as empty data attributes for the root page.
        context["gameday_id"] = gameday_id or ""
        context["game_id"] = game_id or ""
        context["page_description"] = (
            f"Live-Ergebnisse und Spielverlauf – {gameday.name}"
            if gameday
            else "Live-Ergebnisse und Spielverlauf – alle Spiele des Tages"
        )
        # The canonical/OG URL is the path form the app itself writes; query
        # URLs never render, they redirect.
        context["canonical_url"] = self.request.build_absolute_uri(self.request.path)
        # The per-game share image only exists for a game path; home and
        # gameday pages keep the site-wide OG image from base.html.
        context["og_image_url"] = (
            self.request.build_absolute_uri(
                reverse(LIVETICKER_V2_RESULT_CARD, kwargs={"game_id": game_id})
            )
            if game_id is not None
            else None
        )
        # The stream is a client switch: the template hands it to the app as a
        # data attribute, and the app keeps polling when it is false.
        context["stream_enabled"] = bool(
            getattr(settings, "LIVETICKER_STREAM_ENABLED", False)
        )
        return context


LIVETICKER_V2_SCOPE = "/liveticker/v2/"
# The per-game result card PNG (F4) lives under the app scope but must never
# be served from a cache: the same URL changes while a game is running.
RESULT_CARD_PREFIX = f"{LIVETICKER_V2_SCOPE}result-card/"

# Committed statics every install must have. Paths are relative to the static
# root and are rendered into the worker at /liveticker/v2/sw.js;
# tests/test_pwa.py asserts each one resolves.
PRECACHE_ASSETS = (
    # The offline boot shell. It is static on purpose (no CSRF token, no
    # server data); the Django-rendered page is never cached.
    "liveticker/v2/app-shell.html",
    # Only used when the shell itself could not be precached.
    "liveticker/v2/offline.html",
    "liveticker/v2/manifest.webmanifest",
    "liveticker/v2/icons/icon-192.png",
    "liveticker/v2/icons/icon-512.png",
    "liveticker/v2/icons/icon-512-maskable.png",
)

# Build output is discovered, not hard-coded: vite.config.v2.mjs may rename or
# add files (bundle, CSS, woff/woff2), and a stale list would 404 on install.
APP_STATIC_DIR = "liveticker/v2"
PRECACHE_BUILD_DIR = "js"
# A committed static used to locate the app's static directory (staticfiles
# can serve several roots, so it is not derived from BASE_DIR).
PRECACHE_ANCHOR = f"{APP_STATIC_DIR}/manifest.webmanifest"


class LivetickerV2ServiceWorkerView(View):
    """The ticker's service worker, served from the app scope.

    Deliberately anonymous and CSRF-free: a worker update behind a login
    redirect (or a 403) would leave every device on its first cached build
    forever. The worker itself caches no live data — the API, the SSE stream
    and the per-game result card are passed straight through.
    """

    public_read = True

    def get(self, request):
        template_path = finders.find("liveticker/v2/sw.js")
        if template_path is None:
            # A deploy that lost the worker must be loud, not a silent 404 that
            # leaves clients on an old worker.
            raise ImproperlyConfigured(
                "liveticker/v2/sw.js is missing from the static files"
            )

        # The worker lives under static/ next to the other PWA assets, so it is
        # rendered from source instead of through the template loader.
        with open(template_path, encoding="utf-8") as handle:
            template = engines["django"].from_string(handle.read())

        body = template.render(
            {
                "cache_version": cache_version(),
                "precache_urls": json.dumps(precache_urls()),
                "app_scope": LIVETICKER_V2_SCOPE,
                "static_prefix": _static_path("liveticker/v2/"),
                "app_shell_url": static("liveticker/v2/app-shell.html"),
                "offline_url": static("liveticker/v2/offline.html"),
                "result_card_prefix": RESULT_CARD_PREFIX,
            }
        )
        return HttpResponse(
            body,
            content_type="application/javascript; charset=utf-8",
            headers={"Cache-Control": "no-cache"},
        )


def precache_assets(static_root=None):
    """Every static file an install stores: committed assets plus build output."""
    return tuple(PRECACHE_ASSETS) + build_assets(static_root)


def build_assets(static_root=None):
    """The files currently in the build directory, sorted.

    ``static_root`` is the app's static directory (the one containing ``js``);
    it is injectable so tests can point at a temp dir and prove the listing is
    dynamic instead of a hard-coded tuple.
    """
    if static_root is None:
        static_root = _static_root()
    if static_root is None:
        return ()
    directory = os.path.join(static_root, PRECACHE_BUILD_DIR)
    if not os.path.isdir(directory):
        return ()
    names = sorted(
        name
        for name in os.listdir(directory)
        if os.path.isfile(os.path.join(directory, name))
    )
    return tuple(f"{APP_STATIC_DIR}/{PRECACHE_BUILD_DIR}/{name}" for name in names)


def precache_urls():
    """Absolute (STATIC_URL-prefixed) URLs the worker installs."""
    return [static(asset) for asset in precache_assets()]


def cache_version():
    """Release version plus a stamp of the built assets.

    The bundle filenames are fixed, so the version is what tells a device that
    a deploy shipped different bytes: a new stamp → a new cache → a fresh
    install.
    """
    return f"{_app_version()}@{_build_stamp()}"


def _app_version():
    """The release version, read from the installed distribution.

    ``league_manager.__version__`` is the canonical value, but an app may not
    import the composition root (import-linter), so the same release number is
    read from the package metadata ``pyproject.toml`` installs.
    """
    try:
        return metadata.version("leaguesphere")
    except metadata.PackageNotFoundError:
        # Not installed (a bare source checkout): the build stamp still
        # invalidates the cache on every asset change.
        return "0.0.0"


def _static_root():
    anchor = finders.find(PRECACHE_ANCHOR)
    if anchor is None:
        return None
    return os.path.dirname(anchor)


def _build_stamp():
    digest = hashlib.sha256()
    for asset in precache_assets():
        path = finders.find(asset)
        if path is None:
            # Missing build output: install fails loudly on the device, and
            # tests/test_pwa.py fails first. Nothing to stamp here.
            continue
        stat = os.stat(path)
        digest.update(f"{asset}:{stat.st_size}:".encode())
        digest.update(_file_digest(path, stat.st_size, stat.st_mtime_ns).encode())
    return digest.hexdigest()[:12]


@lru_cache(maxsize=64)
def _file_digest(path, size, mtime_ns):
    """Content hash of one asset, memoised on (path, size, mtime)."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(256 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _static_path(asset):
    """The URL path of a static asset, for prefix matching inside the worker."""
    return urlparse(static(asset)).path


class SwissStandingsPublicView(TemplateView):
    """
    Public round-standings page for a Swiss gameday (no sign-in).

    Serves the same standings query the organizer's round-control panel
    uses (win=2/draw=1 plus 2 pts per bye) as plain server-side HTML, so
    Swiss tournament standings can be shared like the liveticker itself.
    """

    template_name = "liveticker/swiss_standings.html"

    def get(self, request, *args, **kwargs):
        gameday = self._get_gameday_or_404(kwargs.get("gameday_id"), request.user)
        service = SwissTournamentService(gameday)
        try:
            standings = service.standings()
            config = service.get_config()
        except SwissTournamentError:
            # Reachable for gamedays without a Swiss setup (or whose canvas
            # was reset): prefer a friendly "no standings yet" page over a 500.
            return self.render_to_response(
                self.get_context_data(
                    gameday=gameday, standings=None, rounds_completed=0, rounds_total=0
                )
            )
        return self.render_to_response(
            self.get_context_data(
                gameday=gameday,
                standings=standings,
                rounds_completed=len(config.get("completedRounds") or []),
                rounds_total=config["rounds"],
            )
        )

    @staticmethod
    def _get_gameday_or_404(gameday_id, user):
        try:
            return hide_drafts(Gameday.objects.all(), user).get(pk=gameday_id)
        except (Gameday.DoesNotExist, ValueError, TypeError):
            raise Http404


# Subscriptions are polled by phones on their own schedule; the ETag makes a
# revalidation a 304 with no payload, so a short TTL is enough.
CALENDAR_CACHE_SECONDS = 300


def _calendar_object_id(kind, team_id=None, league_id=None, gameday_id=None):
    """The id of the URL converter, normalised across the three feed routes."""
    return {"team": team_id, "league": league_id, "gameday": gameday_id}[kind]


def _calendar_state(request, kind, object_id):
    """Resolve the calendar scope once per request (the ETag and body share it)."""
    cached = getattr(request, "_calendar_state", None)
    if cached is None or cached[0] != (kind, object_id):
        cached = ((kind, object_id), calendar_state(kind, object_id))
        request._calendar_state = cached
    return cached[1]


def calendar_etag(request, kind, team_id=None, league_id=None, gameday_id=None):
    object_id = _calendar_object_id(kind, team_id, league_id, gameday_id)
    return _calendar_state(request, kind, object_id).etag


@require_safe
@condition(etag_func=calendar_etag)
def calendar_feed(request, kind, team_id=None, league_id=None, gameday_id=None):
    """One ICS subscription feed for a team, league or gameday.

    Public on purpose (a phone's calendar app has no session) and outside the
    service-worker scope, so a worker update never has to know about it. An
    unknown id (or a draft gameday) is a 404; a known target without games is
    a valid, empty calendar.
    """
    object_id = _calendar_object_id(kind, team_id, league_id, gameday_id)
    state = _calendar_state(request, kind, object_id)
    if state.scope is None:
        raise Http404
    body = build_calendar(calendar_games(state.scope.games), calendar_name(state.scope))
    response = HttpResponse(body, content_type="text/calendar; charset=utf-8")
    patch_cache_control(response, public=True, max_age=CALENDAR_CACHE_SECONDS)
    return response


calendar_feed.public_read = True


# A live card changes with the score, but a shared link's preview is fetched
# rarely; the ETag/Last-Modified pair makes a revalidation a cheap 304.
RESULT_CARD_CACHE_SECONDS = 60


def _result_card_state(request, game_id):
    """Resolve the card's game once per request (validators and body share it)."""
    cached = getattr(request, "_result_card_state", None)
    if cached is None or cached[0] != game_id:
        cached = (game_id, result_card_state(game_id, request.user))
        request._result_card_state = cached
    return cached[1]


def result_card_etag(request, game_id):
    return _result_card_state(request, game_id).etag


def result_card_last_modified(request, game_id):
    return _result_card_state(request, game_id).last_modified


@require_safe
@condition(etag_func=result_card_etag, last_modified_func=result_card_last_modified)
def result_card(request, game_id):
    """The 1200x630 share image of one game, as PNG.

    Public like the ticker page it belongs to, and draft-hiding uses the same
    rule, so a card can never show a game its page would 404. The image is
    rendered fresh per request (no payload cache): Pillow takes milliseconds,
    and the validators spare it on every revalidation.
    """
    state = _result_card_state(request, game_id)
    if state.game is None:
        raise Http404
    response = HttpResponse(
        render_result_card(card_from_game(state.game)), content_type="image/png"
    )
    patch_cache_control(response, public=True, max_age=RESULT_CARD_CACHE_SECONDS)
    return response


# Anonymous read-only by contract (see the docstring): no catalogue action.
result_card.public_read = True
