"""Server-side GitHub client for the guided feedback flow.

The token stays in settings and is never handed to the model or the browser.
Every function validates the response shape so the API can report an honest
failure instead of inventing an issue number or URL.
"""

import requests
from django.conf import settings

DEFAULT_REPOSITORY = "dachrisch/leaguesphere"
API_ROOT = "https://api.github.com"
SEARCH_URL = API_ROOT + "/search/issues"
USER_URL = API_ROOT + "/user"
TIMEOUT = 10
_logins = {}


class GitHubError(Exception):
    """A GitHub call failed; ``uncertain`` means the write may have succeeded."""

    def __init__(self, message, *, uncertain=False, status=None):
        super().__init__(message)
        self.uncertain = uncertain
        self.status = status


def repository():
    """``owner/name`` the issues go to; a setting, so stage can use a test repo."""
    return getattr(settings, "CHAT_GITHUB_ISSUES_REPOSITORY", "") or DEFAULT_REPOSITORY


def issues_url():
    return "{}/repos/{}/issues".format(API_ROOT, repository())


def _issue_prefix():
    return "https://github.com/{}/issues/".format(repository())


def configured():
    return bool(getattr(settings, "CHAT_GITHUB_ISSUES_TOKEN", ""))


def _headers():
    return {
        "Authorization": "Bearer {}".format(settings.CHAT_GITHUB_ISSUES_TOKEN),
        "Accept": "application/vnd.github+json",
        "Content-Type": "application/json",
    }


def _call(method, url, *, params=None, json=None):
    try:
        response = method(
            url, params=params, json=json, headers=_headers(), timeout=TIMEOUT
        )
    except requests.RequestException as exc:
        raise GitHubError("github request failed", uncertain=True) from exc

    status = getattr(response, "status_code", 0)
    if status >= 500 or status in (408, 429):
        raise GitHubError("github temporary failure", uncertain=True, status=status)
    if status >= 400:
        raise GitHubError("github request rejected", uncertain=False, status=status)

    try:
        return response.json()
    except ValueError as exc:
        raise GitHubError("github returned invalid json", uncertain=True) from exc


def _items(data):
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise GitHubError("github search response malformed", uncertain=True)
    return items


def _match(item):
    if not isinstance(item, dict):
        return None
    number = item.get("number")
    title = item.get("title")
    url = item.get("html_url")
    if not isinstance(number, int) or not isinstance(title, str):
        return None
    if not isinstance(url, str) or not url.startswith(_issue_prefix()):
        return None
    return {"number": str(number), "title": title, "url": url}


def search_issues(query, label):
    """Return open issues that look related; never claim a certain duplicate."""
    q = "repo:{} is:issue is:open label:{} {}".format(repository(), label, query)
    data = _call(requests.get, SEARCH_URL, params={"q": q, "per_page": 5})
    matches = []
    for item in _items(data):
        match = _match(item)
        if match is not None:
            matches.append(match)
        if len(matches) == 5:
            break
    return matches


def token_login():
    """The login the token acts as; asked once per token and process."""
    token = settings.CHAT_GITHUB_ISSUES_TOKEN
    if token not in _logins:
        data = _call(requests.get, USER_URL)
        login = data.get("login") if isinstance(data, dict) else None
        if not isinstance(login, str) or not login:
            raise GitHubError("github user response malformed", uncertain=True)
        _logins[token] = login
    return _logins[token]


def find_issue_by_marker(marker, since):
    """Find the issue this run created, by its unguessable body marker.

    Used after an uncertain create so a retry does not open a duplicate. A
    title match is not enough: another user's issue can carry the same title.
    The issue must contain the marker and be authored by the token's account.

    The issues list is read instead of ``/search/issues``: search is indexed
    with a delay, so an issue created seconds ago is often not found there,
    and the retry would open a duplicate.
    """
    login = token_login()
    data = _call(
        requests.get,
        issues_url(),
        params={
            "creator": login,
            "state": "all",
            "since": since.isoformat(),
            "sort": "created",
            "direction": "desc",
            "per_page": 100,
        },
    )
    if not isinstance(data, list):
        raise GitHubError("github issues response malformed", uncertain=True)
    for item in data:
        match = _match(item)
        if match is None or "pull_request" in item:
            continue
        if marker not in str(item.get("body") or ""):
            continue
        author = item.get("user") if isinstance(item.get("user"), dict) else {}
        if author.get("login") == login:
            return match
    return None


def create_issue(title, body, labels):
    data = _call(
        requests.post,
        issues_url(),
        json={"title": title, "body": body, "labels": labels},
    )
    number = data.get("number") if isinstance(data, dict) else None
    url = data.get("html_url") if isinstance(data, dict) else None
    if not isinstance(number, int) or not isinstance(url, str):
        raise GitHubError("github create response malformed", uncertain=True)
    if not url.startswith(_issue_prefix()):
        raise GitHubError("github create response malformed", uncertain=True)
    return {"issue_number": str(number), "issue_url": url}


def close_issue(number, comment):
    """Comment, then close as not planned. The reporter's text stays as is.

    A PATCH with ``body`` would replace the issue text; GitHub keeps edit
    history, so that would not even remove what was published.
    """
    _call(
        requests.post,
        "{}/{}/comments".format(issues_url(), number),
        json={"body": comment},
    )
    data = _call(
        requests.patch,
        "{}/{}".format(issues_url(), number),
        json={"state": "closed", "state_reason": "not_planned"},
    )
    if not isinstance(data, dict):
        raise GitHubError("github close response malformed", uncertain=True)
    return {"state": data.get("state") or "closed"}
