"""Domain signals gamedays emits for other apps.

``game_milestone`` fires inside the caller's transaction, after the game
state is written. A receiver that writes its own row (the liveticker push
outbox) commits or rolls back with the game write, so an alert never exists
for a write that did not commit and a rolled-back write leaves no alert.

Keyword args: ``kind`` (``kickoff``/``touchdown``/``final``), ``game_id`` and
``ref`` (the TeamLog sequence of a touchdown, empty otherwise).
"""

from django.dispatch import Signal

game_milestone = Signal()
