"""Where a request names its active league (R13, R14).

Three sources, in a fixed order: the URL kwarg ``league_slug``, the
``X-LeagueSphere-League`` header (only on a token-authenticated request), and
the session key ``active_league`` set by the league switcher. Never a POST/PUT
body and never a query parameter. Without a source a request has no league,
and a view resolves it from the object (R26).

The two explicit sources (URL and header) must agree: a disagreement is a
conflict, refused with a 403 and audited (R14). The session is a preference,
not a claim, so a URL or header simply overrides it.

``access.middleware`` resolves the slugs to league ids (this module imports no
models) and stores the result on the request; ``core.authz.drf`` decides whether
the header applies once DRF has authenticated the request.
"""

from dataclasses import dataclass
from typing import Optional

URL_KWARG = "league_slug"
HEADER = "HTTP_X_LEAGUESPHERE_LEAGUE"
SESSION_KEY = "active_league"
# The request attribute the middleware stores the sources under.
REQUEST_ATTR = "authz_league_sources"


class SourceConflict(Exception):
    """The URL and the token header name different leagues (R14)."""


class UnknownLeague(Exception):
    """An explicit source names a league that does not exist (R15: 404)."""


@dataclass(frozen=True)
class LeagueSources:
    """The league ids each source named (``None``: the source is absent).

    ``header_slug`` is the header as sent: a header naming an unknown league
    has a slug but no id.
    """

    url: Optional[int] = None
    url_slug: Optional[str] = None
    header: Optional[int] = None
    header_slug: Optional[str] = None
    session: Optional[int] = None

    def league(self, token: bool) -> Optional[int]:
        """The active league: URL, then header (``token`` requests only), then session.

        Raises ``SourceConflict`` when URL and header disagree, and
        ``UnknownLeague`` when the applicable header names no league.
        """
        if token and self.header_slug:
            if self.header is None:
                raise UnknownLeague(self.header_slug)
            if self.url is not None and self.url != self.header:
                raise SourceConflict(self.url_slug, self.header_slug)
            return self.header
        return self.url if self.url is not None else self.session


NO_SOURCES = LeagueSources()
