"""Server-side GitHub client for the guided feedback flow.

The token stays in settings and is never handed to the model or the browser.
Every function validates the response shape so the API can report an honest
failure instead of inventing an issue number or URL.
"""

import requests
from django.conf import settings

REPOSITORY = "dachrisch/leaguesphere"
API_ROOT = "https://api.github.com"
SEARCH_URL = API_ROOT + "/search/issues"
ISSUES_URL = API_ROOT + "/repos/{}/issues".format(REPOSITORY)
ISSUE_PREFIX = "https://github.com/{}/issues/".format(REPOSITORY)
UPLOAD_URL = "https://uploads.github.com/user-attachments/assets"
ATTACHMENT_PREFIX = "https://github.com/user-attachments/"
TIMEOUT = 10
_repository_id_cache = {}


class GitHubError(Exception):
    """A GitHub call failed; ``uncertain`` means the write may have succeeded."""

    def __init__(self, message, *, uncertain=False, status=None):
        super().__init__(message)
        self.uncertain = uncertain
        self.status = status


def configured():
    return bool(getattr(settings, "GITHUB_TOKEN", ""))


def _headers():
    return {
        "Authorization": "Bearer {}".format(settings.GITHUB_TOKEN),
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
    if not isinstance(url, str) or not url.startswith(ISSUE_PREFIX):
        return None
    return {"number": str(number), "title": title, "url": url}


def search_issues(query, label):
    """Return open issues that look related; never claim a certain duplicate."""
    q = "repo:{} is:issue is:open label:{} {}".format(REPOSITORY, label, query)
    data = _call(requests.get, SEARCH_URL, params={"q": q, "per_page": 5})
    matches = []
    for item in _items(data):
        match = _match(item)
        if match is not None:
            matches.append(match)
        if len(matches) == 5:
            break
    return matches


def find_recent_issue(title, since):
    """Find an issue with the exact title created after ``since``.

    Used after an uncertain create so a retry does not open a duplicate.
    """
    quoted = '"{}"'.format(title.replace('"', " "))
    q = "repo:{} is:issue in:title {} created:>={}".format(
        REPOSITORY, quoted, since.strftime("%Y-%m-%d")
    )
    data = _call(requests.get, SEARCH_URL, params={"q": q, "per_page": 10})
    for item in _items(data):
        match = _match(item)
        if match is None:
            continue
        if (
            " ".join(match["title"].split()).casefold()
            == " ".join(title.split()).casefold()
        ):
            return match
    return None


def _repository_id():
    if "value" not in _repository_id_cache:
        data = _call(requests.get, "{}/repos/{}".format(API_ROOT, REPOSITORY))
        repo_id = data.get("id") if isinstance(data, dict) else None
        if not isinstance(repo_id, int):
            raise GitHubError("github repository response malformed", uncertain=True)
        _repository_id_cache["value"] = repo_id
    return _repository_id_cache["value"]


def upload_image(name, content_type, data):
    """Upload a screenshot through the endpoint ``gh --attach`` uses.

    GitHub documents no REST API for issue attachments; this bearer-token
    endpoint is the same asset store the web upload uses.
    """
    params = {
        "name": name,
        "content_type": content_type,
        "repository_id": _repository_id(),
    }
    headers = {
        "Authorization": "Bearer {}".format(settings.GITHUB_TOKEN),
        "Accept": "application/json",
        "Content-Type": content_type,
    }
    try:
        response = requests.post(
            UPLOAD_URL, params=params, headers=headers, data=data, timeout=30
        )
    except requests.RequestException as exc:
        raise GitHubError("github upload failed", uncertain=True) from exc

    status = getattr(response, "status_code", 0)
    if status >= 500 or status in (408, 429):
        raise GitHubError(
            "github upload temporary failure", uncertain=True, status=status
        )
    if status >= 400:
        raise GitHubError("github upload rejected", uncertain=False, status=status)

    try:
        payload = response.json()
    except ValueError as exc:
        raise GitHubError(
            "github upload returned invalid json", uncertain=True
        ) from exc
    url = payload.get("url") if isinstance(payload, dict) else None
    if not isinstance(url, str) or "github.com/user-attachments/" not in url:
        raise GitHubError("github upload response malformed", uncertain=True)
    return url if url.startswith("https://") else "https://" + url


def create_issue(title, body, labels):
    data = _call(
        requests.post,
        ISSUES_URL,
        json={"title": title, "body": body, "labels": labels},
    )
    number = data.get("number") if isinstance(data, dict) else None
    url = data.get("html_url") if isinstance(data, dict) else None
    if not isinstance(number, int) or not isinstance(url, str):
        raise GitHubError("github create response malformed", uncertain=True)
    if not url.startswith(ISSUE_PREFIX):
        raise GitHubError("github create response malformed", uncertain=True)
    return {"issue_number": str(number), "issue_url": url}


def close_issue(number, comment):
    data = _call(
        requests.patch,
        "{}/{}".format(ISSUES_URL, number),
        json={"state": "closed"},
    )
    _call(
        requests.post,
        "{}/{}/comments".format(ISSUES_URL, number),
        json={"body": comment},
    )
    if not isinstance(data, dict):
        raise GitHubError("github close response malformed", uncertain=True)
    return {"state": data.get("state") or "closed"}
