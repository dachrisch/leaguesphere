"""One navigation catalogue for the header's panels and omnisearch.

The catalogue is assembled from the app menus' own ``get_menu_items`` so the
permission checks that decide which menu items a request sees stay the single
source of truth. It offers two views of the same data:

* ``sections``: the ordered "Alle Bereiche" / mobile columns, dividers dropped;
* ``entries``: the flat search list as ``page`` and ``account`` entries, plus
  the request's account entries.

All ids are stable semantic keys (section key + the item's ``MenuItem`` key),
never translated text, so saved links and search state survive a language
switch. The translated-label map is only a fallback for older items without an
explicit key.

Building the catalogue is query-flat: it calls ``get_menu_items`` once (which
memoizes on the request) and does no other database work beyond what the
account header already does.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, Iterable, List

from urllib.parse import urlencode

from django.conf import settings
from django.urls import reverse
from django.utils import translation
from django.utils.html import strip_tags
from django.utils.text import slugify

from core.authz.menu import menu_can
from league_manager.utils.utils import get_menu_items

_SECTION_ORDER = (
    "spieltage",
    "ligatabelle",
    "offizielle",
    "team",
    "orga",
    "auswertungen",
    "notifications",
)

_SECTION_ALIASES = {
    "spieltage": "spieltage",
    "gamedays": "spieltage",
    "gameday": "spieltage",
    "gamedays.menu.title": "spieltage",
    "ligatabelle": "ligatabelle",
    "league table": "ligatabelle",
    "league-table": "ligatabelle",
    "leaguetable": "ligatabelle",
    "offizielle": "offizielle",
    "officials": "offizielle",
    "officials.menu.title": "offizielle",
    "team": "team",
    "teams": "team",
    "passcheck.menu.title": "team",
    "orga": "orga",
    "organisation": "orga",
    "organization": "orga",
    "gamedays.menu.admin_title": "orga",
    "auswertungen": "auswertungen",
    "analytics": "auswertungen",
    "journey.menu.title": "auswertungen",
    "notifications": "notifications",
    "benachrichtigungen": "notifications",
    "notifications.menu.section": "notifications",
}

# (section key, label) -> stable label key. The translated label cannot be the
# id because the menu modules return the already-translated text; mapping both
# language variants to the owning catalog key keeps ids language-independent.
_LABEL_KEYS = {
    ("spieltage", "Übersicht"): "gamedays.menu.overview",
    ("spieltage", "Overview"): "gamedays.menu.overview",
    ("spieltage", "Spieltag ansehen"): "gamedays.menu.view_gameday",
    ("spieltage", "View gameday"): "gamedays.menu.view_gameday",
    ("ligatabelle", "Ligatabelle"): "league_table.menu.title",
    ("offizielle", "Übersicht"): "officials.menu.overview",
    ("offizielle", "Overview"): "officials.menu.overview",
    ("offizielle", "Statistik"): "officials.menu.statistics",
    ("offizielle", "Statistics"): "officials.menu.statistics",
    ("offizielle", "Alle Einsätze"): "officials.menu.all_assignments",
    ("offizielle", "All assignments"): "officials.menu.all_assignments",
    ("offizielle", "Offizielle Einträge"): "officials.menu.entries",
    ("offizielle", "Official entries"): "officials.menu.entries",
    ("offizielle", "Moodle Report"): "officials.menu.moodle_report",
    ("offizielle", "Moodle-Bericht"): "officials.menu.moodle_report",
    ("offizielle", "Moodle report"): "officials.menu.moodle_report",
    ("offizielle", "Moodle Kurse synchronisieren"): "officials.menu.moodle_sync",
    ("offizielle", "Moodle Lizenz check"): "officials.menu.moodle_license_check",
    ("offizielle", "Moodle-Lizenzprüfung"): "officials.menu.moodle_license_check",
    ("offizielle", "Moodle license check"): "officials.menu.moodle_license_check",
    ("offizielle", "Meine Einsätze"): "officials.menu.my_assignments",
    ("offizielle", "My assignments"): "officials.menu.my_assignments",
    ("team", "Team Map"): "gamedays.menu.team_map",
    ("team", "Übersicht"): "passcheck.menu.overview",
    ("team", "Overview"): "passcheck.menu.overview",
    ("team", "offene Spielerwechsel"): "passcheck.menu.open_transfers",
    ("team", "Open player transfers"): "passcheck.menu.open_transfers",
    ("team", "Player erstellen"): "passcheck.menu.create_player",
    ("team", "Spieler erstellen"): "passcheck.menu.create_player",
    ("team", "Create player"): "passcheck.menu.create_player",
    ("team", "Passcheck"): "passcheck.menu.scorecard_passcheck",
    ("team", "Pass check"): "passcheck.menu.scorecard_passcheck",
    ("team", "📱 Scorecard"): "passcheck.menu.scorecard_v2",
    ("team", "📡 Liveticker"): "passcheck.menu.liveticker_v2",
    ("team", "📡 Live ticker"): "passcheck.menu.liveticker_v2",
    ("team", "📺 Widget einbetten"): "share.menu.embed_widget",
    ("team", "📺 Embed widget"): "share.menu.embed_widget",
    ("orga", "Rollen verwalten"): "access.menu.rollen_verwalten",
    ("orga", "Rollen-Verwaltung"): "access.menu.rollen_verwalten",
    ("orga", "Role management"): "access.menu.rollen_verwalten",
    ("orga", "Liga-Verwaltung"): "access.menu.liga_verwaltung",
    ("orga", "League administration"): "access.menu.liga_verwaltung",
    ("orga", "Spieltag erstellen"): "gamedays.menu.create_gameday",
    ("orga", "Create gameday"): "gamedays.menu.create_gameday",
    ("orga", "Backend"): "gamedays.menu.backend",
    ("orga", "🎨 Spieltag Designer"): "gameday_designer.menu.designer",
    ("orga", "🎨 Gameday Designer"): "gameday_designer.menu.designer",
    ("orga", "📊 Live Status"): "gameday_designer.menu.live_status",
    ("orga", "offene Spielerwechsel"): "passcheck.menu.open_transfers",
    ("orga", "Open player transfers"): "passcheck.menu.open_transfers",
    ("orga", "offene Spieleränderungen"): "passcheck.menu.pass_number_requests",
    ("orga", "Open player changes"): "passcheck.menu.pass_number_requests",
    ("orga", "Spielberichtsbogen"): "matchreport.menu.spielberichtsbogen",
    ("orga", "Match report"): "matchreport.menu.spielberichtsbogen",
    ("auswertungen", "Journey Dashboard"): "journey.menu.dashboard",
    ("notifications", "Benachrichtigungen"): "notifications.menu.inbox",
    ("notifications", "Notifications"): "notifications.menu.inbox",
    ("notifications", "E-Mail-Einstellungen"): "notifications.menu.settings",
    ("notifications", "Email settings"): "notifications.menu.settings",
}

_NON_WORD = re.compile(r"[^\W_]+", re.UNICODE)


class NavCatalogue(dict):
    """The navigation catalogue: ``sections`` and ``entries`` as a dict."""

    def __init__(
        self,
        sections: Iterable[Dict[str, Any]] = (),
        entries: Iterable[Dict[str, Any]] = (),
    ):
        super().__init__(sections=list(sections), entries=list(entries))

    @property
    def sections(self) -> List[Dict[str, Any]]:
        return self["sections"]

    @property
    def entries(self) -> List[Dict[str, Any]]:
        return self["entries"]


def _clean_label(value: Any) -> str:
    text = str(value) if value is not None else ""
    return re.sub(r"\s+", " ", strip_tags(text)).strip()


def _slug(value: str) -> str:
    normalized = re.sub(r"[._\s]+", "-", value)
    slug = slugify(normalized)
    if slug:
        return slug
    return "item"


def _fold(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value.casefold())
    return normalized.encode("ascii", "ignore").decode("ascii")


def _section_key(name: str) -> str:
    normalized = " ".join(name.casefold().split())
    return _SECTION_ALIASES.get(normalized, _slug(normalized))


def _label_key(section_key: str, label: str, key: str = None) -> str:
    if key:
        return str(key)
    return _LABEL_KEYS.get((section_key, label), label)


def _unique_id(base: str, used: set) -> str:
    candidate = base
    suffix = 2
    while candidate in used:
        candidate = f"{base}-{suffix}"
        suffix += 1
    used.add(candidate)
    return candidate


def _keywords(*parts: str) -> List[str]:
    keywords: List[str] = []
    seen = set()

    def add(value: str) -> None:
        if value and value not in seen:
            seen.add(value)
            keywords.append(value)

    for part in parts:
        text = str(part).strip().casefold()
        add(text)
        add(_fold(text))
        for token in _NON_WORD.findall(text):
            add(token)
            add(_fold(token))
    return keywords


def build_nav_catalogue(request) -> NavCatalogue:
    """Build the header navigation catalogue for ``request``."""
    used_ids: set = set()
    grouped: Dict[str, Dict[str, Any]] = {}
    seen_keys: List[str] = []

    menu_items = get_menu_items(request)
    for raw_name, menu in (menu_items or {}).items():
        menu_name = _clean_label(menu.get("name", raw_name))
        section_key = _section_key(menu_name)
        if section_key not in grouped:
            grouped[section_key] = {
                "key": section_key,
                "name": menu_name,
                "items": [],
            }
            seen_keys.append(section_key)
        section = grouped[section_key]

        for menu_item in menu.get("items") or []:
            if not isinstance(menu_item, dict) or menu_item.get("is_divider"):
                continue
            label = _clean_label(menu_item.get("name"))
            if not label:
                continue
            label_key = _label_key(section_key, label, menu_item.get("key"))
            item_id = _unique_id(f"{section_key}-{_slug(label_key)}", used_ids)
            section["items"].append(
                {
                    "id": item_id,
                    "label": label,
                    "url": menu_item.get("url", ""),
                    "static": bool(menu_item.get("static", False)),
                }
            )

    ordered_keys = [key for key in _SECTION_ORDER if key in grouped]
    ordered_keys.extend(key for key in seen_keys if key not in _SECTION_ORDER)

    sections: List[Dict[str, Any]] = []
    entries: List[Dict[str, Any]] = []
    for section_key in ordered_keys:
        section = grouped[section_key]
        if not section["items"]:
            continue
        section["items"].sort(key=lambda item: str(item["label"]).casefold())
        sections.append(
            {
                "key": section["key"],
                "name": section["name"],
                "items": section["items"],
            }
        )
        for item in section["items"]:
            entries.append(
                {
                    "id": item["id"],
                    "kind": "page",
                    "label": item["label"],
                    "section": section["name"],
                    "url": item["url"],
                    "keywords": _keywords(item["label"], section["name"], item["id"]),
                }
            )

    entries.extend(_action_entries(request))
    entries.extend(_account_entries(request))
    return NavCatalogue(sections=sections, entries=entries)


def _access_header(request) -> Any:
    from access.templatetags.access_header import access_header

    return access_header({"request": request})


def _account_entry(
    label_key: str,
    label: str,
    url: str,
    section: str,
    *extra_keywords: str,
) -> Dict[str, Any]:
    entry_id = f"account-{_slug(label_key)}"
    return {
        "id": entry_id,
        "kind": "account",
        "label": label,
        "section": section,
        "url": url,
        "keywords": _keywords(label, section, entry_id, *extra_keywords),
    }


def _action_entry(
    key: str,
    label: str,
    url: str,
    section: str,
    *extra_keywords: str,
) -> Dict[str, Any]:
    # Same stable-id contract as page items: derive the id from an explicit
    # catalog key, never from the translated label.
    entry_id = f"action-{_slug(key)}"
    return {
        "id": entry_id,
        "kind": "action",
        "label": label,
        "section": section,
        "url": url,
        "keywords": _keywords(label, section, entry_id, *extra_keywords),
    }


def _action_entries(request) -> List[Dict[str, Any]]:
    """Quick actions offered by omnisearch (season/league pickers, create)."""
    section = translation.gettext("league_manager.nav.actions_section")
    entries = [
        _action_entry(
            "league_manager.nav.switch_season",
            translation.gettext("league_manager.nav.switch_season"),
            reverse("league-gameday-list"),
            section,
            "saison",
            "spielzeit",
            "jahr",
            "season",
            "year",
        ),
        _action_entry(
            "league_manager.nav.choose_league",
            translation.gettext("league_manager.nav.choose_league"),
            reverse("league-gameday-list"),
            section,
            "liga",
            "league",
        ),
    ]
    user = getattr(request, "user", None)
    if menu_can(
        request,
        "gameday.create",
        legacy=lambda: bool(getattr(user, "is_staff", False)),
    ):
        entries.append(
            _action_entry(
                "league_manager.nav.create_gameday",
                translation.gettext("league_manager.nav.create_gameday"),
                reverse("league-gameday-create-chooser"),
                section,
                "spieltag",
                "anlegen",
                "erstellen",
                "gameday",
                "create",
            )
        )
    return entries


def _language_entry(request, section: str) -> List[Dict[str, Any]]:
    languages = [code for code, _name in getattr(settings, "LANGUAGES", [])]
    if len(languages) < 2:
        return []
    current = translation.get_language().split("-")[0]
    other = next((code for code in languages if code != current), languages[0])
    next_path = request.get_full_path()
    url = (
        f"{reverse('set_language')}?{urlencode({'language': other, 'next': next_path})}"
    )
    language_names = [
        name for _code, name in getattr(settings, "LANGUAGES", [])
    ] + languages
    return [
        _account_entry(
            "league_manager.nav.switch_language",
            translation.gettext("league_manager.nav.switch_language"),
            url,
            section,
            *language_names,
        )
    ]


def _account_entries(request) -> List[Dict[str, Any]]:
    section = translation.gettext("league_manager.nav.account_section")
    user = getattr(request, "user", None)
    authenticated = bool(getattr(user, "is_authenticated", False))
    entries: List[Dict[str, Any]] = []

    if authenticated:
        access = _access_header(request)
        if access:
            entries.append(
                _account_entry(
                    "league_manager.nav.my_accesses",
                    translation.gettext("league_manager.nav.my_accesses"),
                    access.get("my_url", ""),
                    section,
                )
            )
            if access.get("roles_url"):
                roles_key = (
                    "league_manager.nav.roles_manage"
                    if access.get("manage_roles")
                    else "league_manager.nav.roles_request"
                )
                entries.append(
                    _account_entry(
                        "league_manager.nav.roles",
                        translation.gettext(roles_key),
                        access["roles_url"],
                        section,
                    )
                )
            if access.get("inbox_url"):
                entries.append(
                    _account_entry(
                        "league_manager.nav.requests",
                        translation.gettext("league_manager.nav.requests"),
                        access["inbox_url"],
                        section,
                    )
                )

    entries.extend(_language_entry(request, section))
    entries.append(
        _account_entry(
            "league_manager.nav.help",
            translation.gettext("league_manager.nav.help"),
            reverse("help-index"),
            section,
        )
    )

    if authenticated:
        logout = _account_entry(
            "league_manager.nav.logout",
            translation.gettext("league_manager.nav.logout"),
            reverse("logout"),
            section,
        )
        logout["method"] = "post"
        entries.append(logout)
    else:
        entries.append(
            _account_entry(
                "league_manager.nav.sign_in",
                translation.gettext("league_manager.nav.sign_in"),
                reverse("login"),
                section,
            )
        )

    return entries
