"""The cached public list of game officials (``GameOfficialListView``).

Importing the module connects the signals that drop the cached copies;
``officials.duty_views`` imports it.
"""

from django.core.cache import caches
from django.db.models.signals import post_delete, post_save

from gamedays.models import Gameday, GameOfficial

# The public list's cache is versioned: a GameOfficial write bumps the version
# (R4-3), so only this page's cached copies go stale, not the whole cache. The
# version lives in the shared file-backed cache (the default cache is per
# worker, and production runs several), so every worker sees the bump.
GAME_OFFICIALS_LIST_CACHE_VERSION = "officials_game_officials_list_cache_version"


def _officials_list_version_cache():
    return caches["snapshot"]


def _game_officials_list_cache_prefix() -> str:
    version = _officials_list_version_cache().get(GAME_OFFICIALS_LIST_CACHE_VERSION, 0)
    return f"game-officials-list-{version}"


def invalidate_game_officials_list_cache() -> None:
    """Drop the public officials list on every worker (R4-3)."""
    shared = _officials_list_version_cache()
    try:
        shared.incr(GAME_OFFICIALS_LIST_CACHE_VERSION)
    except ValueError:  # no version yet: any value newer than "0" will do
        shared.set(GAME_OFFICIALS_LIST_CACHE_VERSION, 1, None)


def _invalidate_game_officials_list_cache(sender, instance, **kwargs):
    """A crew change must not wait for the public list to expire (R4-3).

    ``GameOfficialListView`` caches the logged-out list for a few minutes under
    a versioned key prefix. Bumping the version drops exactly those cached
    copies on the next request; this replaces the staff "Clear cache" button
    (removed in R4-3) without clearing unrelated caches.
    """
    invalidate_game_officials_list_cache()


post_save.connect(
    _invalidate_game_officials_list_cache,
    sender=GameOfficial,
    dispatch_uid="officials.invalidate_game_officials_list_cache_on_save",
)
post_delete.connect(
    _invalidate_game_officials_list_cache,
    sender=GameOfficial,
    dispatch_uid="officials.invalidate_game_officials_list_cache_on_delete",
)


def _invalidate_list_on_gameday_save(sender, instance, **kwargs):
    """The public list hides drafts, so publishing a gameday changes it."""
    invalidate_game_officials_list_cache()


post_save.connect(
    _invalidate_list_on_gameday_save,
    sender=Gameday,
    dispatch_uid="officials.invalidate_game_officials_list_cache_on_gameday_save",
)
