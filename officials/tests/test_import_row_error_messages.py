"""Pure unit tests for the officials import per-row error mapping.

The bulk import's AJAX answer must never echo exception text back to the
browser (CWE-209 / CodeQL py/stack-trace-exposure). These helpers need no
database, so this file runs without the LXC test DB.
"""

from django.db import Error as DatabaseError

from gamedays.models import Gameinfo
from officials.import_views import _entry_error_message, _import_row_error_message
from officials.models import Official
from officials.service.association_resolution import UnknownAssociationError
from officials.service.game_official_entries import AmbiguousGameOfficialError


def test_import_row_error_messages_never_use_exception_text():
    assert (
        _import_row_error_message(Gameinfo.DoesNotExist())
        == "gameinfo_id nicht gefunden!"
    )
    assert (
        _import_row_error_message(Official.DoesNotExist())
        == "official_id nicht gefunden!"
    )
    assert (
        _import_row_error_message(UnknownAssociationError("Atlantis"))
        == "Unbekannter Verband - Zeile nicht importiert"
    )
    assert (
        _import_row_error_message(DatabaseError("Data too long for column"))
        == "Datenbankfehler - Zeile vermutlich zu lang für ein Feld"
    )
    assert (
        _import_row_error_message(AmbiguousGameOfficialError("Spiel 7"))
        == "Mehrere bestehende Einträge - Zeile nicht importiert"
    )
    assert (
        _import_row_error_message(TypeError("gameinfo_id muss eine Zahl sein!"))
        == "Ungültige Zahl in dieser Zeile"
    )
    assert (
        _import_row_error_message(ValueError("bad row"))
        == "Ungültiger Wert in dieser Zeile"
    )
    assert (
        _import_row_error_message(RuntimeError("boom"))
        == "Zeile konnte nicht importiert werden"
    )


def test_manual_entry_form_keeps_its_own_validation_text():
    """The staff-facing manual form still gets the entry classes' German
    guidance; only the bulk import answer is fixed."""
    assert (
        _entry_error_message(Gameinfo.DoesNotExist()) == "gameinfo_id nicht gefunden!"
    )
    assert _entry_error_message(ValueError("bad row")) == "bad row"
    assert _entry_error_message(RuntimeError()) == ""
