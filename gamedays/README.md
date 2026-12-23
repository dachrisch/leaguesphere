# Gamedays App

The core Django application responsible for tournament management, gameday scheduling, and the underlying business logic of competitions.

## Key Components
- `models.py`: Definitions for Gameday, Gameinfo, Gameresult, and Team associations.
- `service/`: Critical business logic for scheduling and result calculation.
- `wizard/`: Multi-step forms for creating and configuring new gamedays.
- `api/`: REST endpoints for gameday data.

## Public pages
- `/gamedays/` (the landing page), `/gamedays/gamedays/` and `/gamedays/gamedays/<year>/`: gamedays of all leagues, grouped by date.
- `/gamedays/gamedays/<year>/<league>/`: league dashboard (`service/league_dashboard.py`, `templates/gamedays/dashboard/`).
- `/gamedays/gamedays/<year>/<league>/statistics`: player and team statistics (`service/league_statistics.py`).

A season on these pages is the calendar year of the gameday date. Browser tests at desktop and phone width: `pytest gamedays/tests/e2e/ --ds=test_settings`.

## Business Rules
This app enforces league-specific rules for game times, field assignments, and tournament progression.
