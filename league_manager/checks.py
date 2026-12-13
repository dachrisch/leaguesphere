from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core.checks import Tags, Warning, register


def _catalog_directories() -> list[Path]:
    """Configured locale paths plus every app's own ``locale/`` directory."""
    directories = [Path(path) for path in settings.LOCALE_PATHS]
    for app_config in apps.get_app_configs():
        path = Path(app_config.path) / "locale"
        if path not in directories:
            directories.append(path)
    return directories


@register(Tags.translation)
def compiled_catalog_check(app_configs, **kwargs):
    """Warn when a configured language catalog has a source but no binary.

    A warning, not an error: jobs that run system checks without compiled
    catalogs (openapi_schema, check_migrations) must not abort on it. The
    Docker build's `test -s` on the .mo files is the hard assertion that
    the shipped image contains them.
    """
    warnings = []
    for language, _display_name in settings.LANGUAGES:
        for locale_path in _catalog_directories():
            po_path = locale_path / language / "LC_MESSAGES" / "django.po"
            if po_path.is_file() and not po_path.with_suffix(".mo").is_file():
                warnings.append(
                    Warning(
                        f"Missing compiled gettext catalog: {po_path.with_suffix('.mo')}",
                        hint=f"Run `python manage.py compilemessages` for {language}.",
                        id="i18n.W001",
                    )
                )
    return warnings
