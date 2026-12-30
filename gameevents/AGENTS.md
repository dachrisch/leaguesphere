# gameevents/ — AGENTS.md

> Module guide. For repo-wide commands, testing setup, and deployment policy see the
> [root AGENTS.md](../AGENTS.md).

## Purpose

The **append-only event store and its projections**. Scorecard v2 writes
sport-neutral events; `gameevents` stores them, projects them into `TeamLog`
rows and `GameState`, serves the read feed, and reconciles/rebuilds a game from
its log. Events are the source of truth for v2 games
([ADR 0026](../docs/topics/architecture/adr/0026-event-store-ownership.md));
games in the explicitly accepted legacy set stay on the legacy read path with
no backfill.

## Role in the system

- `.importlinter` declares the one allowed sibling edge `gamedays : gameevents`.
  `gamedays` owns `Gameinfo`, `Gameresult`, `TeamLog`; the projector reproduces
  the legacy `GameLogCreator` rows **exactly** (names, values, sequence, author
  quirks). Do not "clean up" the projection without a golden-case change.
- The canonical write endpoint delegates the two write guards to
  `gamedays.api.write_guards` (`device_lock_response`, `finished_game_response`)
  and calls `GameService.write_projected_gamelog` for `Gameresult` — never
  reimplement scoring or lock rules here.
- The rule definition and event vocabulary are data:
  `sport/flag_football_5v5.json` (IFAF 2023 edition) is loaded by
  `service/rules.py`; `service/vocabulary.py` exposes `code`/`wire`/`label`.
  Wire names are persisted data — never change them. `scripts/check_event_literals.py`
  rejects new literals outside the vocabulary.

## Key files

- `models.py` — `GameEvent` (append-only, unique `(game, seq)`,
  `(game, client_id, seq)`; `undo_of` PROTECT; `team_log` link) and
  `GameState` (`last_seq` cursor, scores, `needs_reconciliation` flag).
- `service/append.py` — `append_submission`: one transaction for sequence
  allocation, replay claim, events, projected rows, flags and state; replay of
  a known `client_id` writes nothing. `AuthorResolver` resolves the actor and
  raises `MissingAuthor` (400) rather than relying on `TeamLog.author=1`.
- `service/projector.py` — pure projector (no Django) for one submission;
  `replay.py` chains submissions for corrections; `rules.py`/`vocabulary.py`
  are Django-free.
- `service/feed.py` — read contract `{state, events, cursor}` + ETag; legacy
  games get a row-derived feed; a flagged projection answers `409` with
  `needs_reconciliation: true`.
- `service/legacy.py`, `undo.py`, `result.py`, `log_payload.py` — legacy
  translation, corrections and result push; `reconcile.py` — `check`/`rebuild`;
  `report.py` — legacy-set digest/report (pure, no queries).
- `api/` — `POST /api/game/<id>/events` (201 applied, 200 replay, 409 sequence
  conflict/finished/lock/v1-owned, 400 invalid), `GET /api/game/<id>/feed?after=<seq>`
  (ETag → 304).
- `management/commands/` — `check_game_projection [--game ID | --all]` (drift
  exits non-zero; legacy games skipped; `--all` is 6 queries in a gameday) and
  `rebuild_game_projection --game ID` (drops only log-owned rows, clears the
  flag). Admin is read-only.

## Conventions & gotchas

- **One writer:** `append_submission`. Never insert/update/delete `GameEvent`
  directly; a correction is a new event pointing at `undo_of` (or a result
  correction event). The log outlives users (`author` SET_NULL).
- **Sequence 0 is the shared bucket** for penalties, clocks, timeouts and
  markers; a correction names those by event (`deleted_rows`), never by
  sequence. A submission's projected rows share the submission's smallest seq.
- **`GameState` is not authoritative** while `needs_reconciliation` is true; a
  legacy undo cannot be expressed as an event, so `undo` flags the state rather
  than inventing events. `Gameresult` is not rebuilt by the reconcile command.
- **Events start at deploy time.** Pre-existing `TeamLog` rows and mixed
  legacy/v2 games are handled by `rebuild` only for groups the log names;
  never pretend the log covers pre-log rows.
- **Author:** every event records `request.user` (or the acting official when
  moderation has no user); `TeamLog.author` is always written explicitly, never
  left to the `default=1` magic id.
- `Gameinfo.event_source` has not landed; ownership is derived from the
  presence of events / source (`is_v2_owned`). Do not assume the column exists.

## Testing

`pytest gameevents/tests --ds=test_settings`. `test_projector_golden.py`
compares the projector against the real legacy writers; keep the golden table
and its real-writer replay green. `gameevents/tests/api/` covers the write
surface (replay, sequence conflict, completion, lock, undo, result correction);
`test_report.py` pins the 6-query `--all` budget. Every DB-touching test asserts
its query count.
