"""Shared limits of the game-event API."""

#: Longest challenge reason the scorecard accepts. The row stores it in
#: ``TeamLog.input``; the model is wider so a future limit change is not a
#: second migration.
MAX_CHALLENGE_TEXT = 250
