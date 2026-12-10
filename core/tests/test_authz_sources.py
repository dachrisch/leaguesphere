import pytest
from django.test import SimpleTestCase

from core.authz.sources import LeagueSources, SourceConflict, UnknownLeague


class TestLeagueSources(SimpleTestCase):
    def test_no_source_no_league(self):
        assert LeagueSources().league(token=True) is None

    def test_url_beats_session(self):
        assert LeagueSources(url=1, url_slug="a", session=2).league(token=False) == 1

    def test_session_is_the_fallback(self):
        assert LeagueSources(session=2).league(token=False) == 2

    def test_header_counts_only_on_a_token_request(self):
        sources = LeagueSources(header=3, header_slug="c", session=2)
        assert sources.league(token=False) == 2
        assert sources.league(token=True) == 3

    def test_header_agreeing_with_url(self):
        sources = LeagueSources(url=1, url_slug="a", header=1, header_slug="a")
        assert sources.league(token=True) == 1

    def test_header_against_url_is_a_conflict(self):
        sources = LeagueSources(url=1, url_slug="a", header=3, header_slug="c")
        with pytest.raises(SourceConflict):
            sources.league(token=True)

    def test_unknown_header_league(self):
        with pytest.raises(UnknownLeague):
            LeagueSources(header_slug="nope").league(token=True)
        # without a token the header is no source at all
        assert LeagueSources(header_slug="nope").league(token=False) is None
