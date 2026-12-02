# Query-assertion inventory (Phase 5 baseline)

The diff-scoped query-assertion gate (`scripts/check_query_assertions.py`) enforces
that every changed DB-touching test asserts its query count, or carries a reviewed
reasoned exemption.

**Global mode is intentionally deferred (decision 2026-12-02).** The
`--global` implementation and the `PENDING` cutoff sentinel remain in the tree as
an opt-in, but no layer or calendar date flips them on. The measured backlog is
2,165 tests; enforcing globally would block every PR for a rule whose ongoing
value is already captured by the diff-scoped gate. Revisit only with an
evidence-based trigger (a zero `--global --report-only` backlog), not a date.

## Baseline (measured 2026-12-01, master `a34514c7a`)

```bash
python3 scripts/check_query_assertions.py --global --report-only --base origin/master
```

| Measure | Count |
|---|---:|
| Python files in scope | 399 |
| DB-touching tests | 2287 |
| Tests asserting a query count | 122 |
| Reviewed exemptions | 0 |
| DB-touching tests without an assertion | 2165 |

The full per-test list is deliberately not committed: it changes with every
test edit and would go stale. Regenerate it with the command above (it prints one
`path::test DB-touching without a query assertion` line per test and never exits
non-zero in `--report-only` mode).

## Global mode (deferred)

The 2,165-test backlog above is recorded for reference, not as an active
remediation plan. If global enforcement is ever revived, clear the backlog with
real assertions or reviewed exemptions first and use the zero report as the
trigger; do not flip a warn-only gate. Exemptions are printed by the checker and
must be listed in the PR body.

## Exemption forms

```python
# query-assertion-exempt: response is a static file, no database access
def test_static_asset(...):
    ...

@pytest.mark.query_assertion_exempt("third-party helper opens its own connection")
def test_helper(...):
    ...
```

An empty reason fails. `skip_query_check` is **not** an exemption.
