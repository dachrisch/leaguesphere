"""Authorization touchpoint for ``passcheck`` (plan rev3 §2 #18).

Passcheck keeps exactly one permission of its own: ``passcheck.run``, the gate on
running a check for a gameday. Its legacy thunk is ``_may_write_roster``, which
stays on the API view because the rule is about the *caller's* team playing or
officiating that gameday.

The roster and transfer actions moved to ``roster.service.roster_authz`` in Phase
R2; verification must not gate them. Like every other touchpoint this is built
*off* and only consumes ``core.authz`` -- never ``access``.
"""

from core.authz import Actor, decide


def passcheck_run_allowed(request, gameday, league=None) -> bool:
    return decide(
        Actor(user=request.user),
        "passcheck.run",
        obj=gameday,
        league=league,
        legacy=lambda: _may_write_roster(request.user, gameday),
    )


def _may_write_roster(user, gameday) -> bool:
    from passcheck.api.views import PasscheckRosterAPIView

    return PasscheckRosterAPIView._may_write_roster(user, gameday)
