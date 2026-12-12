from pathlib import Path

from django.conf import settings
from django.core.checks import Error, Tags, register


@register(Tags.translation)
def compiled_catalog_check(app_configs, **kwargs):
    """Ensure every configured language catalog with a source has a binary."""
    errors = []
    for language, _display_name in settings.LANGUAGES:
        for locale_path in settings.LOCALE_PATHS:
            po_path = Path(locale_path) / language / "LC_MESSAGES" / "django.po"
            if po_path.is_file() and not po_path.with_suffix(".mo").is_file():
                errors.append(
                    Error(
                        f"Missing compiled gettext catalog: {po_path.with_suffix('.mo')}",
                        hint=f"Run `python manage.py compilemessages` for {language}.",
                        id="i18n.E001",
                    )
                )
    return errors
