"""Shared limits of the game-event API."""

#: Longest challenge reason the scorecard accepts. The row stores it in
#: ``TeamLog.input``; the model is wider so a future limit change is not a
#: second migration.
MAX_CHALLENGE_TEXT = 250

#: Longest event code. A penalty's code is its configured name, and the rule
#: book has names of 80 characters.
MAX_EVENT_CODE = 255
