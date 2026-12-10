#!/usr/bin/env python3
"""The reaper may only judge the row that currently backs the account.

`db_user` is deterministic (`dbeaver_prod_<handle>`) and stays on dropped rows,
so `dbaccess_request` keeps one person's whole history under that single key.
On 2026-11-20 the verdict read `MIN(created_at)` over every row with that key:
a session created at 08:00Z was dropped as `past-cap` at 08:55Z - 3m50s after
the sidecar activated it - because a 13.11. row was still in the table, 166
hours old. Every later session for that person died the same way.

These tests render the REAL template (no copy of the query lives here) and pin
the two halves of the fix:

  * the cap is measured only over rows that currently back the account
    (`approved`/`active`/`revoke_requested`/`expired`), so a historical
    `dropped` row can never drive it;
  * `approved` is part of that live set - it is the window between CREATE USER
    and the row update, which the session-kill pass already spares.

They also pin the session-kill pass: it must decide by existence, not by a
join. `db_user` is deterministic and stays on every historical row, so
`LEFT JOIN ... ON r.db_user = p.user` fanned a live session out into one row
per past request and an old `dropped` row matched the kill predicate - the
sweep then cut a session whose request was `active` (measured 2026-11-20).

The cap itself stays `${CAP_H}` from the role, never a literal.
"""

import re
import unittest
from pathlib import Path

import jinja2

ROLE = Path(__file__).resolve().parents[2] / "roles/ls_dbeaver_access"
TEMPLATE = ROLE / "templates/ls-db-access-reap.sh.j2"

# One stack is enough to exercise the verdict; fields are those discover.yml
# passes. `admin_env_path` is empty for an app-owned stack (prod is one).
STACKS = [
    dict(
        db_container="leaguesphere.db",
        db_name="web35_db8",
        grant_host_pattern="172.25.%",
        ttl_cap_hours=8,
        admin_env_path="",
    )
]

LIVE_STATES = ("approved", "active", "revoke_requested", "expired")

VERDICT = re.compile(
    r"verdict=\$\(sql \"\$DB_CONTAINER\" <<SQL\n(?P<sql>.*?)\nSQL\n\)",
    re.DOTALL,
)

# Both sweeps feed a `while read` loop from a heredoc. The session-kill one is
# the query over information_schema.processlist.
LOOP_SQL = re.compile(
    r"done < <\(sql \"\$DB_CONTAINER\" <<SQL\n(?P<sql>.*?)\nSQL\n\)",
    re.DOTALL,
)

LIVE_SESSION_STATES = ("approved", "active")


def render() -> str:
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(TEMPLATE.parent)),
        undefined=jinja2.StrictUndefined,
    )
    return env.get_template(TEMPLATE.name).render(dbeaver_stacks=STACKS)


def verdict_sql() -> str:
    match = VERDICT.search(render())
    if match is None:
        raise AssertionError(
            'the verdict query is no longer a `sql "$DB_CONTAINER" <<SQL` '
            "heredoc - update this test together with the template"
        )
    return " ".join(match.group("sql").split())


class VerdictQueryTest(unittest.TestCase):
    def setUp(self):
        self.sql = verdict_sql()
        self.where = self.sql.split("WHERE", 1)[1] if "WHERE" in self.sql else ""

    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_rendered_stack_carries_the_role_cap(self):
        self.assertIn("leaguesphere.db|web35_db8|172.25.%|8|", render())

    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_verdict_keys_on_the_deterministic_account(self):
        self.assertIn("db_user='${user}'", self.where)

    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_cap_is_measured_only_over_live_rows(self):
        # The regression: without a state predicate, MIN(created_at) reaches
        # back to the person's first-ever session and everything is past-cap.
        self.assertIn("state IN (", self.where)
        for state in LIVE_STATES:
            self.assertIn(f"'{state}'", self.where)

    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_historical_dropped_rows_cannot_drive_the_cap(self):
        states = re.search(r"state IN \(([^)]*)\)", self.where)
        self.assertIsNotNone(states, "the verdict must filter by state")
        listed = re.findall(r"'([^']+)'", states.group(1))
        self.assertNotIn("dropped", listed)
        self.assertNotIn("failed", listed)

    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_mint_window_is_not_reaped(self):
        # `approved` is live: the sidecar holds it between CREATE USER and the
        # UPDATE that flips the row to 'active'.
        self.assertIn("'approved'", self.where)

    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_verdict_branches_stay_in_order(self):
        self.assertRegex(
            self.sql,
            r"WHEN COUNT\(\*\) = 0 THEN 'no-request-row' "
            r"WHEN MIN\(created_at\) < NOW\(\) - INTERVAL \$\{CAP_H\} HOUR "
            r"THEN 'past-cap' "
            r"ELSE 'ok'",
        )

    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_cap_comes_from_the_role_not_a_literal(self):
        self.assertIn("INTERVAL ${CAP_H} HOUR", self.sql)
        self.assertNotRegex(self.sql, r"INTERVAL \d+ HOUR")


def kill_sql() -> str:
    """The session-kill query: the loop heredoc that reads the processlist."""
    matches = [m.group("sql") for m in LOOP_SQL.finditer(render())]
    candidates = [m for m in matches if "p.user" in m]
    if len(candidates) != 1:
        raise AssertionError(
            "the session-kill query is no longer a `done < <(sql ... <<SQL` "
            "heredoc over the processlist - update this test with the template"
        )
    return " ".join(candidates[0].split())


class SessionKillQueryTest(unittest.TestCase):
    def setUp(self):
        self.sql = kill_sql()
        self.where = self.sql.split("WHERE", 1)[1]

    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_decision_is_an_existence_test_not_a_join(self):
        # The regression: a join on db_user fans a live session out over every
        # historical request, and one old `dropped` row is enough to kill it.
        self.assertNotIn("JOIN", self.sql.upper())
        self.assertIn("NOT EXISTS", self.sql.upper())

    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_existence_test_looks_only_at_live_rows(self):
        states = re.search(r"state IN \(([^)]*)\)", self.sql)
        self.assertIsNotNone(states, "the existence test must filter by state")
        listed = tuple(re.findall(r"'([^']+)'", states.group(1)))
        self.assertEqual(listed, LIVE_SESSION_STATES)

    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_historical_rows_cannot_keep_a_session_alive_or_kill_it(self):
        # States that end a session must not be read as live here, and a row
        # that is gone entirely (NULL) must still kill.
        for state in ("dropped", "failed", "revoke_requested", "expired"):
            self.assertNotIn(f"'{state}'", self.sql)

    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_kill_targets_only_the_minted_accounts(self):
        # The template doubles the backslashes for the unquoted heredoc, so the
        # rendered script carries `\\_` (MySQL then sees `\_`).
        self.assertIn(r"p.user LIKE 'dbeaver\\_prod\\_%'", self.where)

    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_mint_window_is_spared(self):
        self.assertIn("'approved'", self.sql)

    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_ledger_update_cannot_overwrite_a_failed_row(self):
        # reap_one must flip only rows that back the account; a `failed` row
        # carries the reason it failed and is not the account's live state.
        rendered = render()
        update = re.search(
            r"UPDATE \\`\$\{DB\}\\`\.\\`dbaccess_request\\`(?P<sql>.*?);",
            rendered,
            re.DOTALL,
        )
        self.assertIsNotNone(update, "reap_one's ledger UPDATE is missing")
        sql = " ".join(update.group("sql").split())
        self.assertNotIn("state <> 'dropped'", sql)
        self.assertIn(
            "state IN ('approved','active','revoke_requested','expired')", sql
        )


class StaleSessionTest(unittest.TestCase):
    """A revoked account's idle sessions must not inherit a newer request.

    2026-11-27: request 14 (5erAdmin) was revoked at 10:47:36Z and request 15
    for the same deterministic `db_user` was activated at 10:48:19Z. The
    existence test in the kill pass then spared the three connections opened
    at 07:16Z by request 14, because *some* row for the account was live. They
    held 3 of the account's 4 slots and the new client got six error 1226s.

    The audit log's CONNECT records are the only connection-start evidence
    MariaDB keeps here (performance_schema is off, processlist has no start
    time). A session that connected before the current live row was activated
    is stale and must be killed; one that connected after must survive.
    """

    def setUp(self):
        self.rendered = render()
        self.sql = " ".join(kill_sql().split())

    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_kill_query_exposes_the_live_activation_boundary(self):
        # Without a boundary per session the loop cannot tell an old
        # connection from a new one for the same account.
        self.assertIn("COALESCE(r.activated_at, r.created_at)", self.sql)
        self.assertIn("AS live_since", self.sql)

    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_kill_query_keeps_the_orphan_existence_test(self):
        # Do not trade the 2026-11-20 fix for this one: an account with no
        # live row must still have all its sessions killed.
        self.assertIn("NOT EXISTS", self.sql.upper())
        self.assertNotIn("JOIN", self.sql.upper())
        self.assertEqual(
            tuple(
                re.findall(
                    r"'([^']+)'", re.search(r"state IN \(([^)]*)\)", self.sql).group(1)
                )
            ),
            LIVE_SESSION_STATES,
        )

    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_connection_start_is_read_from_the_audit_log(self):
        self.assertIn("/var/lib/mysql/server_audit.log", self.rendered)
        # Audit fields: 1 = timestamp, 5 = connection id, 7 = CONNECT.
        self.assertIn("$5 == pid", self.rendered)
        self.assertIn('$7 == "CONNECT"', self.rendered)

    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_stale_connection_is_killed_with_a_reason(self):
        self.assertIn("connect_time", self.rendered)
        self.assertIn("before activation ${live_since}", self.rendered)
        # Fractions on activated_at must not make a same-second connection
        # compare as older.
        self.assertIn("${live_since%%.*}", self.rendered)

    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_missing_audit_record_is_not_treated_as_stale(self):
        # If the audit log is rotated or the plugin is off, keep the session:
        # only positive evidence of an old CONNECT may justify a kill.
        self.assertIn("no CONNECT record for ${user} (pid ${pid})", self.rendered)


if __name__ == "__main__":
    unittest.main()
