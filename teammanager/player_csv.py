"""Read the player CSV the team page uploads into ``UserProfile`` rows."""

import csv
import io
from datetime import datetime

from django.core.exceptions import ValidationError
from django.db import transaction

from gamedays.models import UserProfile

COLUMNS = 5


class PlayerCsvError(ValueError):
    """The file cannot be read; ``line`` names the bad row, if it is one."""

    def __init__(self, line=None):
        super().__init__(line)
        self.line = line


def _decode(raw: bytes) -> str:
    """Excel writes UTF-8 (with a BOM) or, on German Windows, cp1252 ("ANSI")."""
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise PlayerCsvError()


def _player_fields(column) -> dict:
    if len(column) < COLUMNS:
        raise ValueError("missing columns")
    fields = {
        "firstname": column[0],
        "lastname": column[1],
        "playernumber": int(column[2]),
        "position": column[3],
        "birth_date": datetime.strptime(column[4].strip(), "%d.%m.%Y").date(),
    }
    # length and range limits, before the database refuses them
    UserProfile(**fields).clean_fields(exclude=["user", "team", "avatar"])
    return fields


def import_players(team, raw: bytes) -> int:
    """Create the file's players in ``team``: all of them, or none on an error."""
    reader = csv.reader(
        io.StringIO(_decode(raw), newline=""), delimiter=";", quotechar="|"
    )
    players = []
    try:
        next(reader, None)  # the header row
        for column in reader:
            if any(value.strip() for value in column):
                players.append(_player_fields(column))
    except (ValueError, ValidationError, csv.Error) as error:
        raise PlayerCsvError(reader.line_num) from error
    if not players:
        raise PlayerCsvError()
    with transaction.atomic():
        for fields in players:
            UserProfile.objects.update_or_create(team=team, **fields)
    return len(players)
