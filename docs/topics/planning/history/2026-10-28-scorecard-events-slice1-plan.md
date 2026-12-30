# Scorecard Events — Slice 1 Implementation Plan

> **Status:** completed — archived 2026-12-30.

**Design:** [Scorecard Event Architecture](./2026-10-28-scorecard-event-architecture.md) (decisions taken 2026-10-28).
**Goal of this slice:** the scorecard app stops writing game state. Its writes become append-only events; the server projects them into today's `TeamLog` shape and serves a feed the liveticker consumes. No app release is required for any task here.

**Branch:** `feat/gameevents-slice1`, off `master`. **No migrations in `gamedays`** — a new app keeps this independent of the scorecard stack (`0046`/`0047`) and Passcheck (`0048`).

---

## Vocabulary (slice 1)

Envelope: `type` + `code` + `side` + `player` + `period` + `payload`.

| `type` | `code` examples | Projected `TeamLog.event` |
|---|---|---|
| `score` | `touchdown`, `pat1`, `pat2`, `safety`, `overtime` | `Touchdown`, `1-Extra-Punkt`, `2-Extra-Punkte`, `Safety`, `Overtime` |
| `penalty` | the configured penalty name | `Strafe` (+ `input` = code) |
| `possession` | `home` / `away` | change-of-possession row (`cop`) |
| `period` | `half_time`, `end` | `Halbzeit` marker / game end |
| `timeout` | `home` / `away` | `Auszeit` |
| `time` | — | `Spielzeit` (payload: minutes) |
| `correction` | `undo` | flips `isDeleted` on the target row |

`TeamLog.half` follows `period` (1/2 today). Values (`Touchdown` = 6, …) stay where they are today — the sport definition that replaces them is slice 2.

---

## T1 — the `gameevents` app and its models

**Files:** `gameevents/{__init__,apps,models,admin}.py`, `gameevents/migrations/0001_initial.py`

- `GameEvent`: `game` (FK `gamedays.Gameinfo`), `seq`, `client_id`, `type`, `code`, `side`, `player`, `period`, `payload` (JSON), `undo_of` (self FK, null), `source`, `client_at`, `received_at`; `UniqueConstraint(game, seq)` and `(game, client_id)`; append-only (no `save()` override — enforced by tests and by never exposing an update path).
- `GameState`: `OneToOne(game)`, `score_home`, `score_away`, `period`, `in_possession`, `last_seq`, `updated_at`.
- `Gameinfo.event_source` is **not** added here (it lives in `gamedays`); slice 1 derives the owner from the presence of events. Record that as a follow-up.
- Admin: read-only listing (no add/change/delete) so the store cannot be edited by hand.
- **Acceptance:** migration applies on an empty DB; both constraints reject duplicates; admin has no write permissions.

## T2 — the projector (pure, no database)

**Files:** `gameevents/service/projector.py`, `gameevents/tests/test_projector.py`

- `apply(state: GameStateValue, event: GameEventValue) -> (GameStateValue, list[TeamLogRow])` with one handler per `type`; `GameStateValue`/`TeamLogRow` are plain dataclasses, so the logic is testable without Django.
- `correction`/`undo` reverses the target's effect (score back, row marked deleted) and never removes the target.
- **Golden test (the acceptance for the whole slice):** for every payload the v2 app sends today, projector output equals the rows `GameLogService` writes today — same `event` names, `player`, `input`, `value`, `half`, `cop`, `isDeleted`. A table of real payloads captured from `GameLogSubmission` fixtures.

## T3 — append endpoint and service

**Files:** `gameevents/api/{urls,views,serializers}.py`, `gameevents/service/append.py`, `gameevents/tests/api/test_append.py`, wiring in `league_manager/urls.py`

`POST /api/game/<id>/events` — the existing `/api/gamelog/<id>` payload is accepted unchanged and translated to the envelope server-side (`from_legacy_event`), so **no app release** is needed.

- device lock (reuse `GameSetup.device_id` + `X-Scorecard-Device`), auth, CSRF — unchanged;
- **device lock and finished-game guard: delegated, both now enforced** — the scorecard stack merged, so the endpoint calls the public `gamedays.api.write_guards.device_lock_response` and `finished_game_response` (shared with the canonical `/api/gamelog/` path) and reuses their status/message; never add a second lock or a second "beendet" refusal here. Order (same as `POST /api/gamelog/`): replay → finished → lock, so an already-applied submission is never pinned by either guard. A submission the canonical endpoint applied is also a replay for `/api/gamelog/` (the claim is read from `GameLogSubmission` **and** the store), so a retry that lands on the other endpoint writes no second row group;
- `client_id` seen → `200 {state, cursor}`, no second apply;
- `seq` ≠ `max+1` → `409 {expected_next}`; unknown `code` → `400` **before** storing;
- one transaction: append → project → `TeamLog` rows + `GameState`;
- `Gameresult` follows through `GameService`'s half-score diff (the legacy writer's rule, not a copy), so a canonical submission is usable for a real game;
- the legacy undo (`DELETE /api/gamelog/<id>`) records a `correction` in the same transaction; a play with no stored event is flagged `GameState.needs_reconciliation` instead of inventing history;
- response: `{state, cursor}`.
- **Acceptance:** duplicate POST is idempotent; gap yields 409 with the expected seq; unknown code stores nothing; projector error rolls the event back; lock rules unchanged; the legacy payload path produces the golden rows of T2 *and* the same `Gameresult` rows; an undo leaves `GameState` equal to a replay and to the rows, twice is a no-op, and an un-evented row is flagged for T6.

## T4 — feed endpoint

**Files:** `gameevents/api/views.py`, `gameevents/service/feed.py`, tests

`GET /api/game/<id>/feed?after=<seq>` → `{state, events, cursor}`; `ETag: "<last_seq>"`, `304` when unchanged. Games with no events → state derived from `TeamLog` (legacy), `events: []`, `cursor: 0`, so the endpoint is always safe to call.

**Acceptance:** `after` returns only newer events; ETag round-trips to 304; a legacy game answers a coherent state; a finished game's state matches its rows.

Implemented decisions (`gameevents/service/feed.py`):

- events are served in the append envelope plus `seq`/`undo_of`/`source`;
- a legacy game's ETag is derived from its rows and `Gameinfo.updated_at`, not
  `"0"` -- a constant validator would answer `304` for a score that changed;
- an empty game (no rows, no events) is a coherent `200` (0:0, period 1,
  cursor 0), not a `404`: "not started" must differ from "wrong game id";
- the reconciliation flag is checked for event-sourced games only; a legacy
  game's rows are the source of truth, so it is always served from them.

## T5 — the liveticker consumes the feed (flag removed in Phase 2)

**Files:** `liveticker/service/liveticker_service.py`, `liveticker/api/views.py`, tests, `league_manager/settings/base.py`

Live games with a `source=v2` event take score/period from `GameState`; ticks remain the projected `TeamLog` rows. Shadow-only and no-event games keep the row-based path. The flag was removed in Phase 2; **the widget payload does not change** — the React app is untouched.

**Acceptance:** an event-sourced game reports the same score, period and last 5 ticks as the row-based path (comparison test on the same fixture); the ETag still changes when a new event arrives; legacy samples stay byte-identical (Phase 2 equivalence).

Implemented decisions (`liveticker/service/liveticker_service.py`,
`liveticker/api/views.py`, `league_manager/settings/base.py`):

- **ticks stay a `TeamLog`-shaped read.** The projected rows *are* the
  projection, so the existing query keeps the ordering (`-created_time`),
  author, text vocabulary and timestamps the widget renders. Re-deriving tick
  dicts from feed envelopes would be a second render path that could disagree
  with the row one during the transition; the flag changes the score/period
  source only.
- flag on, an event-sourced game takes its **total score** from `GameState`.
  `Gameresult`'s half scores are still maintained by the write path, so the
  total equals `fh + sh` for a consistent game (the parity test asserts it).
- **period** is applied as the displayed half (`1. Halbzeit`/`2. Halbzeit`)
  only for a game whose `Gameinfo.status` is already in progress; selection is
  untouched. A finished game keeps `beendet`, so the widget still shows its
  "already finished" state.
- a `needs_reconciliation` projection is skipped **for that game** and the row
  path answers instead (never a 409 or a blank game in public). One warning per
  request names all affected games, not one per game.
- the ETag adds `GameState` (`count`, `max(last_seq)`, score sums,
  `updated_at`) **only when the flag is on**, so a possession event that writes
  no `TeamLog` row still invalidates the response. Flag off keeps the pre-T5
  validator byte-identical.

## T6 — reconciliation and rebuild

**Files:** `gameevents/management/commands/{check_game_projection,rebuild_game_projection}.py`, tests, docs

- `check_game_projection [--game ID] [--all]`: compares projected `GameState` + `TeamLog` against replays; non-zero exit on drift, prints the first offending `seq`.
- `rebuild_game_projection --game ID`: truncates the projection for that game and replays the log; refuses when the game is `legacy`.
- **Acceptance:** a deliberately corrupted `<state>`/row is detected with the offending seq; rebuild restores equality; both refuse to touch legacy games.

Implemented decisions (`gameevents/service/reconcile.py`, `gameevents/management/commands/`):

- ownership is by `TeamLog.sequence`: the log owns the groups it produced
  (`> 0`) and never sequence 0 (the shared bucket of penalties, clocks and
  markers the scorecard also wrote before the log existed). Rebuild therefore
  repairs a mixed game instead of deleting pre-log rows;
- a state-only difference has no row to point at and is reported at the log's
  last `seq`; a row difference reports its own (lower) sequence;
- `check --all` is five queries for the whole gameday (events, states, rows,
  results, game ids), independent of event count; a legacy game is skipped,
  never failed; drift exits non-zero;
- `rebuild` refuses a legacy game because there is no log to replay, and does
  not touch `Gameresult` (that table is maintained by the write path, not
  projected).

---

## Order and gates

T1 → T2 (golden test) → T3 → T4 → **T6** → T5 (flag off by default).

T6 moved ahead of T5 (this plan first listed T5 before T6): reconciliation has
to exist **before** the liveticker reads event-derived state. Otherwise the
first game the log cannot express (a legacy undo, flagged
`needs_reconciliation`) would reach a consumer with no command that can repair
and verify it. The implemented order is therefore **T4 (feed) → T6
(check/rebuild) → T5 (consume the feed)**.

Each task: failing test first, `pytest` green, `check_migrations`, `check_scope_coverage.py` updated for the new app, one signed commit. T5 stays behind the flag, so the slice can merge without changing what stage serves.

## Explicitly not in this slice

Sport definitions (`I4.x`), the template-driven UI, async workers, statistics, quarters, Telegram/fantasy, replaying historical games, `Gameinfo.event_source` (derived from event presence for now).

## Rollout

1. Merged with `SCORECARD_EVENT_FEED=off` — the append path stored events and kept writing identical rows; nothing user-visible changed.
2. On stage, run `check_game_projection --all` after a gameday: expect zero drift.
3. Phase 2 ran the full flag-ON validation on the agent stage, then made the event path permanent and removed the flag after a gameday rehearsal on ref vs cand (no prod soak; this plan's historical rollout step is complete).
