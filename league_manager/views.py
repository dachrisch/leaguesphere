from urllib.parse import urlsplit

from django.http import HttpResponse, JsonResponse
from django.utils.translation import get_language, gettext
from django.views.decorators.http import require_safe
from django.views.generic import TemplateView
from django.conf import settings

from league_manager.constants import (
    DATA_LICENSE_CREDIT,
    DATA_LICENSE_ID,
    DATA_LICENSE_URL,
    STATIC_INFO_PATHS,
)
from league_manager.public_openapi import public_openapi_document

DATABASE_ERROR_HTML = """<!DOCTYPE html>
<html lang="%(lang)s">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta http-equiv="refresh" content="10">
    <title>%(title)s - LeagueSphere</title>
    <link crossorigin="anonymous" href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/css/bootstrap.min.css" rel="stylesheet">
    <style>
        body { background-color: #f8f9fa; display: flex; align-items: center; justify-content: center; height: 100vh; margin: 0; }
        .error-container { max-width: 600px; padding: 2rem; background: white; border-radius: 8px; box-shadow: 0 4px 6px rgba(0,0,0,0.1); text-align: center; }
        h1 { color: #dc3545; }
    </style>
</head>
<body>
    <div class="error-container">
        <h1>%(title)s</h1>
        <p class="lead mt-4">
            %(lead)s
        </p>
        <div class="alert alert-warning mt-4" role="alert">
            %(working)s
        </div>
        <p class="text-muted small mt-4">
            %(thanks)s
        </p>
    </div>
</body>
</html>"""


def database_error_html():
    # Static response to avoid any context processors or database-dependent template rendering
    return DATABASE_ERROR_HTML % {
        "lang": get_language(),
        "title": gettext("league_manager.db_error.title"),
        "lead": gettext("league_manager.db_error.lead"),
        "working": gettext("league_manager.db_error.working"),
        "thanks": gettext("league_manager.db_error.thanks"),
    }


def database_error_view(request):
    return HttpResponse(database_error_html(), content_type="text/html", status=503)


def agent_card_json_view(request):
    card = {
        "name": "LeagueSphere Assistant",
        "description": (
            "Helps visitors find flag-football gamedays, live scores, league "
            "standings, teams and officials assignments on LeagueSphere."
        ),
        "url": "https://leaguesphere.app",
        "provider": {
            "organization": "LeagueSphere",
            "url": "https://leaguesphere.app",
        },
        "version": "1.0.0",
        "protocolVersion": "1.0",
        "preferredTransport": "HTTP",
        "capabilities": {},
        "defaultInputModes": ["text/plain"],
        "defaultOutputModes": ["text/plain"],
        "skills": [
            {
                "id": "live-scores",
                "name": "Live scores",
                "description": "Current scores and game status for today's gamedays",
                "tags": ["scores", "liveticker", "live"],
                "examples": ["What is the current score in league west?"],
            },
            {
                "id": "league-table",
                "name": "League standings",
                "description": "Standings per league and season, including tie-breaks",
                "tags": ["standings", "table", "league"],
                "examples": ["Show the standings for ff-bl season 6"],
            },
            {
                "id": "gameday-info",
                "name": "Gameday information",
                "description": "Schedules, results and progress for gamedays",
                "tags": ["gameday", "schedule", "results"],
                "examples": ["When is the next gameday?"],
            },
        ],
        "documentation": {
            "siteOverview": STATIC_INFO_PATHS["llms"],
            "dynamicData": STATIC_INFO_PATHS["llms-dynamic"],
            "facts": STATIC_INFO_PATHS["facts"],
            "openapi": STATIC_INFO_PATHS["openapi"],
            "agents": STATIC_INFO_PATHS["agents"],
            "security": STATIC_INFO_PATHS["security"],
        },
    }
    return JsonResponse(card)


@require_safe
def public_openapi_view(request):
    """The OpenAPI document of the public API (/api/snapshot/ only).

    Public contract: docs/topics/features/public-api/snapshot-v1.md.
    """
    return JsonResponse(public_openapi_document())


public_openapi_view.public_read = True


def facts_json_view(request):
    facts = {
        "name": "LeagueSphere",
        "url": "https://leaguesphere.app",
        "description": (
            "Web platform for organizing flag-football league play: gameday "
            "schedules, live scores, league standings, team rosters, and "
            "officials assignments."
        ),
        "sport": "American flag football",
        "locale": "de-DE",
        "entities": ["Season", "League", "Gameday", "Game", "Team", "Official"],
        # The snapshot is the only official public API; other /api/ paths are internal.
        "publicApi": {
            "url": "/api/snapshot/",
            "official": True,
            "description": (
                "The official public API; anonymous, read-only, cross-origin. "
                "Other /api/ paths are internal."
            ),
            "openapi": STATIC_INFO_PATHS["openapi"],
        },
        "dataLicense": {
            "id": DATA_LICENSE_ID,
            "url": DATA_LICENSE_URL,
            "credit": DATA_LICENSE_CREDIT,
            "details": STATIC_INFO_PATHS["data-license"],
        },
        "dynamicEndpoints": [
            {
                "url": "/api/snapshot/",
                "description": (
                    "Official public API: gamedays filtered by team, league, season, year "
                    "or date, with opt-in games, logs, teams (full names, logos), "
                    "standings and today's live scores via ?include="
                ),
                "updateFrequency": (
                    "ETag on every response; rebuilt at most every 30 seconds "
                    "while games are live"
                ),
                "auth": "none",
                "crossOrigin": True,
                "schemaVersion": 1,
            },
        ],
        "snapshotPolicy": (
            "A game is final once its status is 'beendet'; a gameday page is "
            "final once all its games are finished. Finalized data is stable "
            "and safe to cite. Use /api/snapshot/ for current data."
        ),
        "agentDocumentation": [
            STATIC_INFO_PATHS["llms"],
            STATIC_INFO_PATHS["llms-full"],
            STATIC_INFO_PATHS["llms-dynamic"],
            STATIC_INFO_PATHS["agents"],
            STATIC_INFO_PATHS["security"],
        ],
    }
    return JsonResponse(facts)


from django.http import Http404, HttpResponseRedirect
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.safestring import mark_safe
from django.utils.translation import get_language
from django.views.decorators.http import require_http_methods
from django.views.i18n import LANGUAGE_QUERY_PARAMETER

from league_manager.help import loader
from league_manager.help.registry import (
    HELP_GROUPS,
    featured_topics,
    get_topic,
    localized,
    ordered_topics,
    visible_to,
)


def redirect_target(request) -> str:
    """``next`` as a path on this site, or ``/``.

    A relative target and an absolute target on this host are both accepted;
    only their path, query and fragment are kept. The result is always built
    with a constant ``/`` prefix (leading slashes and backslashes are
    stripped), so the visitor can never choose the scheme or the host --
    ``//evil.example`` and ``https://evil.example`` cannot survive.
    """
    next_url = (request.POST.get("next") or request.GET.get("next") or "").strip()
    if not next_url:
        return "/"
    parsed = urlsplit(next_url)
    if parsed.scheme or parsed.netloc:
        # An absolute target is only followed on this host (and over https
        # when the request is secure); anything else falls back to the root.
        if not url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            return "/"
    local = "/" + parsed.path.lstrip("/\\")
    if parsed.query:
        local += "?" + parsed.query
    if parsed.fragment:
        local += "#" + parsed.fragment
    # Django's guard is the sanitizer CodeQL recognises for a redirect target.
    # It is always True for the relative path built above.
    if not url_has_allowed_host_and_scheme(
        local, allowed_hosts=None
    ):  # pragma: no branch -- always True for a relative path; CodeQL redirect sanitizer
        return "/"
    return local


def enabled_language_code(requested) -> str | None:
    """The enabled language code equal to ``requested``, or ``None``.

    The request value is only compared: the code that is written to the
    cookie always comes from settings.LANGUAGES, so a request can select an
    enabled language but can never inject its own text into the cookie.
    """
    if not requested:
        return None
    for code, _label in settings.LANGUAGES:
        if code == requested:
            return code
    return None


@require_http_methods(["GET", "POST"])
def set_language(request):
    """Change only the visitor's own language cookie.

    Self-service: the cookie is the visitor's own context, and this view
    checks here that the requested language is enabled in
    settings.LANGUAGES before setting it. Django's own view accepts
    English unconditionally (check_for_language always passes for "en"),
    which would bypass that gate. URLs
    in this project are not language-prefixed, so no translated redirect
    is needed.
    """
    response = HttpResponseRedirect(redirect_target(request))
    # The header switcher is a pair of plain links (no form to shift the
    # page's form indices), so GET is accepted like Django's own language
    # URLs; a POST keeps working for the language-select widgets.
    lang_code = enabled_language_code(
        request.POST.get(LANGUAGE_QUERY_PARAMETER)
        or request.GET.get(LANGUAGE_QUERY_PARAMETER)
    )
    if lang_code is not None:
        response.set_cookie(
            settings.LANGUAGE_COOKIE_NAME,
            lang_code,
            max_age=settings.LANGUAGE_COOKIE_AGE,
            path=settings.LANGUAGE_COOKIE_PATH,
            domain=settings.LANGUAGE_COOKIE_DOMAIN,
            secure=settings.LANGUAGE_COOKIE_SECURE,
            httponly=settings.LANGUAGE_COOKIE_HTTPONLY,
            samesite=settings.LANGUAGE_COOKIE_SAMESITE,
        )
    return response


set_language.self_service = True


class DemoInfoView(TemplateView):
    template_name = "demo/demo_info.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["demo_mode"] = getattr(settings, "DEMO_MODE", False)
        context["demo_credentials"] = [
            {
                "username": "admin@demo.local",
                "password": "DemoAdmin123!",
                "role": "Administrator",
                "description": "Full system access, user management",
            },
            {
                "username": "referee@demo.local",
                "password": "DemoRef123!",
                "role": "Referee",
                "description": "Match officiating and scoring",
            },
            {
                "username": "manager@demo.local",
                "password": "DemoMgr123!",
                "role": "Team Manager",
                "description": "Team management and roster control",
            },
            {
                "username": "user@demo.local",
                "password": "DemoUser123!",
                "role": "Regular User",
                "description": "Viewing standings and league information",
            },
        ]
        return context


def _topic_context(topic, lang):
    return {
        "slug": topic.slug,
        "title": localized(topic.title, lang),
        "summary": localized(topic.summary, lang),
        "icon": topic.icon,
        "video": topic.video,
        "tutorial": topic.tutorial,
    }


def _help_groups_context(lang, include_featured=True, user=None):
    topics = [topic for topic in ordered_topics() if visible_to(topic, user)]
    if not include_featured:
        topics = [topic for topic in topics if not topic.featured]
    groups = []
    for key, meta in sorted(HELP_GROUPS.items(), key=lambda item: item[1]["order"]):
        group_topics = [
            _topic_context(topic, lang) for topic in topics if topic.group == key
        ]
        if group_topics:
            groups.append(
                {
                    "key": key,
                    "title": localized(meta["title"], lang),
                    "topics": group_topics,
                }
            )
    return groups


class HelpIndexView(TemplateView):
    template_name = "help/index.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        lang = loader.normalize_language(get_language())
        user = self.request.user
        context["title"] = localized({"de": "Hilfe", "en": "Help"}, lang)
        context["featured_topics"] = [
            _topic_context(topic, lang)
            for topic in featured_topics()
            if visible_to(topic, user)
        ]
        context["help_groups"] = _help_groups_context(
            lang, include_featured=False, user=user
        )
        return context


class HelpTopicView(TemplateView):
    template_name = "help/topic.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        slug = kwargs.get("slug")
        topic = get_topic(slug)
        if topic is None or not visible_to(topic, self.request.user):
            raise Http404(f"Unknown help topic: {slug}")

        lang = loader.normalize_language(get_language())
        context["title"] = localized(topic.title, lang)
        context["topic"] = _topic_context(topic, lang)
        context["topic_html"] = mark_safe(loader.render_topic(topic, lang))

        topics = [
            item for item in ordered_topics() if visible_to(item, self.request.user)
        ]
        index = topics.index(topic)
        context["prev_topic"] = (
            _topic_context(topics[index - 1], lang) if index > 0 else None
        )
        context["next_topic"] = (
            _topic_context(topics[index + 1], lang) if index < len(topics) - 1 else None
        )
        context["help_groups"] = _help_groups_context(lang, user=self.request.user)
        return context
