"""Pure card builders for the personal home page.

One function per card, no database access and no template logic: the service
layer fetches, these functions decide what the page says. Every card returns
the same small dict shape so the template stays dumb:

    {"key", "title", "severity", "severity_text", "summary", "rows", "links"}

``severity_text`` always states the meaning in words - colour alone must never
be the only carrier (issue #2078).

Strings are rendered at call time (``gettext``) so a card speaks the request's
language; the module-level severity table is lazy and only read through
``_severity_text``, which returns plain text.
"""

from datetime import date

from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.utils.translation import ngettext

SEVERITY_DANGER = "danger"
SEVERITY_WARNING = "warning"
SEVERITY_OK = "ok"
SEVERITY_INFO = "info"

SEVERITY_TEXT = {
    SEVERITY_DANGER: gettext_lazy("home.cards.severity.open"),
    SEVERITY_WARNING: gettext_lazy("home.cards.severity.attention"),
    SEVERITY_OK: gettext_lazy("home.cards.severity.done"),
    SEVERITY_INFO: gettext_lazy("home.cards.severity.info"),
}


def _severity_text(status: str) -> str:
    return str(SEVERITY_TEXT[status])


def _format_date(day: date) -> str:
    return day.strftime("%d.%m.%Y")


def _countdown(day: date, today: date) -> str:
    days = (day - today).days
    if days == 0:
        return _("home.cards.countdown.today")
    if days > 0:
        return ngettext(
            "home.cards.countdown.in_days_one",
            "home.cards.countdown.in_days_other",
            days,
        ) % {"days": days}
    return ngettext(
        "home.cards.countdown.days_ago_one",
        "home.cards.countdown.days_ago_other",
        abs(days),
    ) % {"days": abs(days)}


def _gameday_label(name, day: date) -> str:
    """The gameday's name plus its date - unless the name already contains it.

    Auto-generated names look like "Gameday on 16.10.2026", so printing both
    would say the date twice.
    """
    formatted = _format_date(day)
    if name and formatted in str(name):
        return formatted
    if name:
        return f"{name} · {formatted}"
    return formatted


def _ago(days: int) -> str:
    """'heute' / 'vor 4 Tagen' / 'vor 8 Wochen' - never 'vor 0 Wochen'."""
    if days <= 0:
        return _("home.cards.ago.today")
    if days < 7:
        return ngettext(
            "home.cards.ago.days_one", "home.cards.ago.days_other", days
        ) % {"days": days}
    weeks = days // 7
    return ngettext("home.cards.ago.weeks_one", "home.cards.ago.weeks_other", weeks) % {
        "weeks": weeks
    }


def _check(status: str, title: str, reason: str, *, url=None, label=None) -> dict:
    return {
        "status": status,
        "status_text": _severity_text(status),
        "title": title,
        "reason": reason,
        "url": url,
        "label": label,
    }


def _check_card(key: str, title: str, checks: list, *, summary: str = "") -> dict:
    open_count = sum(1 for check in checks if check["status"] != SEVERITY_OK)
    if any(check["status"] == SEVERITY_DANGER for check in checks):
        severity = SEVERITY_DANGER
    elif any(check["status"] == SEVERITY_WARNING for check in checks):
        severity = SEVERITY_WARNING
    else:
        severity = SEVERITY_OK
    return {
        "key": key,
        "title": title,
        "severity": severity,
        "severity_text": _severity_text(severity),
        "summary": summary,
        "rows": checks,
        "open_count": open_count,
        "links": [],
    }


def next_gameday_card(gameday, games, today: date):
    """Countdown, date, field and first kickoff of the team's next gameday."""
    if gameday is None:
        return None

    rows = []
    for game in games:
        kickoff = game["scheduled"]
        kickoff_text = (
            kickoff.strftime("%H:%M")
            if kickoff
            else _("home.cards.next_gameday.time_open")
        )
        rows.append(
            {
                "text": _("home.cards.next_gameday.row")
                % {
                    "kickoff": kickoff_text,
                    "field": game["field"],
                    "opponent": game["opponent"],
                },
                "opponent": game["opponent"],
                "previous_score": game.get("previous_score"),
            }
        )

    summary = _("home.cards.next_gameday.summary") % {
        "gameday": gameday.name,
        "date": _format_date(gameday.date),
        "countdown": _countdown(gameday.date, today),
    }
    if games and games[0]["scheduled"]:
        summary += _("home.cards.next_gameday.first_kickoff") % {
            "time": games[0]["scheduled"].strftime("%H:%M")
        }
    fields = sorted({game["field"] for game in games}) if games else []
    if len(fields) == 1:
        summary += _("home.cards.next_gameday.field") % {"field": fields[0]}
    elif len(fields) > 1:
        summary += _("home.cards.next_gameday.fields") % {"count": len(fields)}

    return {
        "key": "next_gameday",
        "title": _("home.cards.next_gameday.title"),
        "severity": SEVERITY_OK,
        "severity_text": _("home.cards.next_gameday.planned"),
        "summary": summary,
        "rows": rows,
        "links": [],
    }


def roster_checks_card(
    active_players: int,
    players_without_jersey: int,
    minimum_player_strength: int | None,
    roster_url: str | None = None,
):
    """Roster checks built only from existing data and the league's own rule.

    Without an ``EligibilityRule`` for the league there is no minimum to check,
    so no roster-size row is invented.
    """
    checks = []

    if minimum_player_strength is not None:
        if active_players < minimum_player_strength:
            checks.append(
                _check(
                    SEVERITY_DANGER,
                    _("home.cards.roster.below_minimum_title")
                    % {
                        "active": active_players,
                        "minimum": minimum_player_strength,
                    },
                    _("home.cards.roster.below_minimum_reason"),
                )
            )
        else:
            checks.append(
                _check(
                    SEVERITY_OK,
                    _("home.cards.roster.minimum_ok_title")
                    % {
                        "active": active_players,
                        "minimum": minimum_player_strength,
                    },
                    _("home.cards.roster.minimum_ok_reason"),
                )
            )

    if players_without_jersey:
        checks.append(
            _check(
                SEVERITY_WARNING,
                ngettext(
                    "home.cards.roster.missing_jersey_one",
                    "home.cards.roster.missing_jersey_other",
                    players_without_jersey,
                )
                % {"count": players_without_jersey},
                _("home.cards.roster.missing_jersey_reason"),
            )
        )
    else:
        checks.append(
            _check(
                SEVERITY_OK,
                _("home.cards.roster.jersey_complete_title"),
                _("home.cards.roster.jersey_complete_reason"),
            )
        )

    card = _check_card("roster_checks", _("home.cards.roster.title"), checks)
    if roster_url is not None:
        card["links"] = [
            {
                "label": _("home.cards.roster.link"),
                "url": roster_url,
                "primary": False,
            }
        ]
    return card


def pending_transfers_card(transfers: list):
    if not transfers:
        return None

    count = len(transfers)
    rows = [
        {
            "text": _("home.cards.transfers.row")
            % {
                "player": transfer["player_name"],
                "since": _format_date(transfer["since"]),
            }
        }
        for transfer in transfers
    ]
    return {
        "key": "pending_transfers",
        "title": ngettext(
            "home.cards.transfers.waiting_one",
            "home.cards.transfers.waiting_other",
            count,
        )
        % {"count": count},
        "severity": SEVERITY_WARNING,
        "severity_text": _severity_text(SEVERITY_WARNING),
        "summary": _("home.cards.transfers.summary"),
        "rows": rows,
        "open_count": count,
        "links": [],
    }


def officials_ready_card(assigned_officials: int):
    if assigned_officials:
        return {
            "key": "officials_ready",
            "title": _("home.cards.officials.assigned_title"),
            "severity": SEVERITY_OK,
            "severity_text": _severity_text(SEVERITY_OK),
            "summary": _("home.cards.officials.assigned_summary")
            % {"count": assigned_officials},
            "rows": [],
            "links": [],
        }
    return {
        "key": "officials_ready",
        "title": _("home.cards.officials.missing_title"),
        "severity": SEVERITY_WARNING,
        "severity_text": _severity_text(SEVERITY_WARNING),
        "summary": _("home.cards.officials.missing_summary"),
        "rows": [],
        "links": [],
    }


def last_gameday_summary_card(
    gameday, own_score, opponent_score, opponent, moments: list
):
    """Score and scoring moments of the last gameday.

    ``moments`` carry jersey numbers only (``TeamLog.player`` is a number, not a
    player reference); names are deliberately never resolved here.
    """
    if gameday is None:
        return None

    own = "–" if own_score is None else own_score
    against = "–" if opponent_score is None else opponent_score

    rows = []
    for moment in moments:
        if moment["player"] is None:
            label = _("home.cards.last_gameday.moment_no_number") % {
                "count": moment["count"]
            }
        else:
            label = _("home.cards.last_gameday.moment_number") % {
                "player": moment["player"],
                "count": moment["count"],
            }
        rows.append({"event": moment["event"], "label": label})

    return {
        "key": "last_gameday",
        "title": _("home.cards.last_gameday.title"),
        "severity": SEVERITY_INFO,
        "severity_text": _severity_text(SEVERITY_INFO),
        "summary": f"{gameday.name} · {_format_date(gameday.date)}",
        "score": f"{own} : {against}",
        "opponent": opponent,
        "moments": rows,
        "rows": rows,
        "links": [],
    }


def table_delta_card(previous_rank, current_rank):
    """Movement caused by the last gameday: rank before it vs. rank now."""
    if previous_rank is None or current_rank is None:
        return None

    if current_rank < previous_rank:
        severity = SEVERITY_OK
        severity_text = _("home.cards.table.improved")
    elif current_rank > previous_rank:
        severity = SEVERITY_WARNING
        severity_text = _("home.cards.table.worsened")
    else:
        severity = SEVERITY_INFO
        severity_text = _("home.cards.table.unchanged")

    return {
        "key": "table_delta",
        "title": _("home.cards.table.title"),
        "severity": severity,
        "severity_text": severity_text,
        "summary": f"{previous_rank} → {current_rank}",
        "text": f"{previous_rank} → {current_rank}",
        "rows": [],
        "links": [],
    }


def staff_readiness_card(
    gameday,
    game_count: int,
    officials_assigned: int,
    understaffed_games: int,
    draft_gamedays: list,
    expiring_licences: int,
):
    checks = []

    if understaffed_games:
        checks.append(
            _check(
                SEVERITY_WARNING,
                ngettext(
                    "home.cards.staff.readiness_understaffed_one",
                    "home.cards.staff.readiness_understaffed_other",
                    understaffed_games,
                )
                % {"count": understaffed_games},
                _("home.cards.staff.readiness_understaffed_reason"),
                label=_("home.cards.staff.action_assign"),
            )
        )
    if draft_gamedays:
        names = ", ".join(draft_gamedays)
        checks.append(
            _check(
                SEVERITY_WARNING,
                ngettext(
                    "home.cards.staff.readiness_draft_one",
                    "home.cards.staff.readiness_draft_other",
                    len(draft_gamedays),
                )
                % {"count": len(draft_gamedays)},
                _("home.cards.staff.readiness_draft_reason") % {"names": names},
                label=_("home.cards.staff.action_check"),
            )
        )
    if expiring_licences:
        checks.append(
            _check(
                SEVERITY_WARNING,
                ngettext(
                    "home.cards.staff.readiness_licence_one",
                    "home.cards.staff.readiness_licence_other",
                    expiring_licences,
                )
                % {"count": expiring_licences},
                _("home.cards.staff.readiness_licence_reason"),
                label=_("home.cards.staff.action_officials"),
            )
        )

    if not checks:
        checks.append(
            _check(
                SEVERITY_OK,
                _("home.cards.staff.readiness_ok_title"),
                _("home.cards.staff.readiness_ok_reason")
                % {
                    "games": game_count,
                    "officials": officials_assigned,
                },
            )
        )

    return _check_card(
        "staff_readiness",
        (
            _("home.cards.staff.readiness_title_with_gameday")
            % {"gameday": gameday.name}
            if gameday is not None
            else _("home.cards.staff.readiness_title")
        ),
        checks,
        summary=_("home.cards.staff.readiness_summary")
        % {
            "officials": officials_assigned,
            "games": game_count,
        },
    )


def staff_gameday_nudge_card(
    league,
    season,
    has_template: bool,
    has_upcoming_gameday: bool,
    season_url: str,
    designer_url: str,
    gameday_create_url: str,
):
    """The chain Saison -> Spieltag for a league with nothing planned.

    Creating a gameday *from a template* happens in the designer, so "Vorlage"
    is not a step of its own - it is the annotation on the gameday step. That
    step and the primary action both point at the designer; the manual form is
    the fallback only.
    """
    if has_upcoming_gameday:
        return None

    if season is not None:
        season_step = {
            "key": "season",
            "label": _("home.cards.staff.step_1"),
            "title": _("home.cards.staff.season_title"),
            "state": "done",
            "text": _("home.cards.staff.season_present") % {"season": season.name},
            "url": season_url,
        }
    else:
        season_step = {
            "key": "season",
            "label": _("home.cards.staff.step_1"),
            "title": _("home.cards.staff.season_title"),
            "state": "missing",
            "text": _("home.cards.staff.season_missing"),
            "url": season_url,
        }

    if has_template:
        annotation = _("home.cards.staff.template_present")
    else:
        annotation = _("home.cards.staff.template_missing")

    gameday_step = {
        "key": "gameday",
        "label": _("home.cards.staff.step_2"),
        "title": _("home.cards.staff.gameday_title"),
        "state": "todo",
        "text": _("home.cards.staff.gameday_create"),
        "annotation": annotation,
        "url": designer_url,
    }

    return {
        "key": "staff_gameday_nudge",
        "title": _("home.cards.staff.nudge_title") % {"league": league},
        "severity": SEVERITY_INFO,
        "severity_text": _severity_text(SEVERITY_INFO),
        "summary": _("home.cards.staff.nudge_summary"),
        "steps": [season_step, gameday_step],
        "rows": [],
        # Step 2 is the action; the classic form is a quiet "…oder" fallback,
        # never a button that could read as the primary way.
        "links": [],
        "fallback": {
            "label": _("home.cards.staff.nudge_fallback"),
            "url": gameday_create_url,
        },
    }


def staff_review_card(
    season_name,
    gameday_count: int,
    is_finished: bool,
    team_count: int,
    league_count: int,
    last_gameday_name,
    last_gameday_date,
    today: date,
    games_total: int,
    games_with_results: int,
):
    """One card summarising the past: last season, and how the last gameday went."""
    if gameday_count == 0:
        summary = _("home.cards.staff.review_no_gameday")
    elif is_finished:
        summary = ngettext(
            "home.cards.staff.review_finished_one",
            "home.cards.staff.review_finished_other",
            gameday_count,
        ) % {"count": gameday_count}
    else:
        summary = ngettext(
            "home.cards.staff.review_running_one",
            "home.cards.staff.review_running_other",
            gameday_count,
        ) % {"count": gameday_count}

    rows = []
    if team_count or league_count:
        rows.append(
            {
                "text": _("home.cards.staff.review_teams_leagues")
                % {"teams": team_count, "leagues": league_count}
            }
        )
    if last_gameday_date is not None:
        rows.append(
            {
                "text": _("home.cards.staff.review_last_gameday")
                % {
                    "gameday": _gameday_label(last_gameday_name, last_gameday_date),
                    "ago": _ago((today - last_gameday_date).days),
                }
            }
        )
    if games_total:
        rows.append(
            {
                "text": _("home.cards.staff.review_games")
                % {"recorded": games_with_results, "total": games_total}
            }
        )

    return {
        "key": "staff_review",
        "title": _("home.cards.staff.review_title") % {"season": season_name},
        "severity": SEVERITY_INFO,
        "severity_text": _severity_text(SEVERITY_INFO),
        "summary": summary,
        "rows": rows,
        "links": [],
    }


def official_next_signup_card(signup):
    if signup is None:
        return {
            "key": "official_signup",
            "title": _("home.cards.official.next_signup_title"),
            "severity": SEVERITY_INFO,
            "severity_text": _severity_text(SEVERITY_INFO),
            "summary": _("home.cards.official.no_signup_summary"),
            "rows": [],
            "links": [],
        }

    return {
        "key": "official_signup",
        "title": _("home.cards.official.next_signup_title"),
        "severity": SEVERITY_OK,
        "severity_text": _("home.cards.official.signed_up"),
        "summary": _("home.cards.official.signup_summary")
        % {
            "gameday": signup["gameday"],
            "date": _format_date(signup["date"]),
            "games": signup["games"],
        },
        "rows": [],
        "links": [],
    }


def official_licence_card(licence_name):
    if licence_name:
        return {
            "key": "official_licence",
            "title": _("home.cards.official.licence_title"),
            "severity": SEVERITY_OK,
            "severity_text": _("home.cards.official.licence_valid"),
            "summary": _("home.cards.official.licence_summary")
            % {"licence": licence_name},
            "rows": [],
            "links": [],
        }
    return {
        "key": "official_licence",
        "title": _("home.cards.official.licence_title"),
        "severity": SEVERITY_WARNING,
        "severity_text": _severity_text(SEVERITY_WARNING),
        "summary": _("home.cards.official.licence_missing"),
        "rows": [],
        "links": [],
    }


def official_open_results_card(games: list):
    if not games:
        return None

    total = sum(game["count"] for game in games)
    rows = [
        {
            "text": _("home.cards.official.open_results_row")
            % {
                "gameday": game["gameday"],
                "field": game["field"],
                "games": game["count"],
            }
        }
        for game in games
    ]
    return {
        "key": "official_open_results",
        "title": _("home.cards.official.open_results_title"),
        "severity": SEVERITY_WARNING,
        "severity_text": _severity_text(SEVERITY_WARNING),
        "summary": ngettext(
            "home.cards.official.open_results_summary_one",
            "home.cards.official.open_results_summary_other",
            total,
        )
        % {"count": total},
        "rows": rows,
        "open_count": total,
        "links": [],
    }


def info_card(key: str, title: str, summary: str, links: list):
    return {
        "key": key,
        "title": title,
        "severity": SEVERITY_INFO,
        "severity_text": _severity_text(SEVERITY_INFO),
        "summary": summary,
        "rows": [],
        "links": links,
    }
