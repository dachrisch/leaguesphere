# Query-assertion inventory (Phase 5 baseline)

The diff-scoped query-assertion gate (`scripts/check_query_assertions.py`) enforces
that every changed DB-touching test asserts its query count, or carries a reviewed
reasoned exemption. The **global** mode is implemented but inert until
`scripts/query_assertion_global_cutoff.txt` holds a reached ISO date (Phase 5
Layer 10).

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

## Clearing the backlog before Layer 10

Layer 10 flips the gate to `--global`. Before that cutoff, the 2165-test backlog
must be reduced by adding real assertions or reviewed exemptions. Do not weaken
the rule to a warning: the plan requires a green global gate, not a warning-only
one. Exemptions are printed by the checker and must be listed in the PR body.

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
