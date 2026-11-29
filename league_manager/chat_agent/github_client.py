"""GitHub issue client used only after an explicit user confirmation.

Credentials stay server-side and are never given to the model or the browser.
"""

import requests
from django.conf import settings

REPOSITORY = "dachrisch/leaguesphere"
ISSUES_URL = "https://api.github.com/repos/{}/issues".format(REPOSITORY)


def configured():
    return bool(getattr(settings, "GITHUB_TOKEN", ""))


def _headers():
    return {
        "Authorization": "Bearer {}".format(settings.GITHUB_TOKEN),
        "Accept": "application/vnd.github+json",
        "Content-Type": "application/json",
    }


def create_issue(title, body, labels):
    response = requests.post(
        ISSUES_URL,
        json={"title": title, "body": body, "labels": labels},
        headers=_headers(),
        timeout=10,
    )
    response.raise_for_status()
    data = response.json()
    return {
        "issue_url": data["html_url"],
        "issue_number": str(data["number"]),
    }


def close_issue(number):
    response = requests.patch(
        "{}/{}".format(ISSUES_URL, number),
        json={
            "state": "closed",
            "body": "Closed via LeagueSphere help chat undo.",
        },
        headers=_headers(),
        timeout=10,
    )
    response.raise_for_status()
    return {"state": "closed"}
