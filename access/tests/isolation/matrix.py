"""The tenancy matrix as test parameters (R5-4).

``scripts/tenancy_matrix.txt`` is the RBAC tenancy inventory (R0-4): one row
per concrete model, with how it reaches its league and whether it is public.
This module reads it through the same parser the CI coverage guard uses
(``scripts/check_tenancy_coverage.py``), so the isolation suite and the guard
can never disagree about the grammar.

Classification used by the suite:

- ``public`` rows are not isolation cases: everyone may read them.
- a ``non-public``/``mixed`` row whose tenant path is ``global`` has no league
  on the row (platform operations, per-user telemetry): there is no tenant to
  isolate, so it is skipped with that reason.
- every other non-public/mixed row is *tenant scoped* and becomes a parameter
  of :mod:`access.tests.isolation.test_isolation`; the suite fails unless the
  row has a case or an entry in ``SKIPS`` (see ``cases.py``).
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import importlib.util
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[3]
MATRIX = REPO / "scripts" / "tenancy_matrix.txt"
CHECKER = REPO / "scripts" / "check_tenancy_coverage.py"


def _checker():
    """``scripts/check_tenancy_coverage.py`` as a module (scripts is no package)."""
    spec = importlib.util.spec_from_file_location("check_tenancy_coverage", CHECKER)
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_tenancy_coverage"] = module
    spec.loader.exec_module(module)
    return module


@dataclass(frozen=True)
class Row:
    """One matrix line: ``app.Model | tenant path | visibility  # reason``."""

    label: str
    tenant: str
    visibility: str
    reason: str = ""

    @property
    def is_public(self) -> bool:
        return self.visibility == "public"

    @property
    def is_mixed(self) -> bool:
        return self.visibility.startswith("mixed:")

    @property
    def mixed_field(self) -> str:
        """The field deciding a ``mixed`` row's visibility ('' otherwise)."""
        return self.visibility.split(":", 1)[1] if self.is_mixed else ""

    @property
    def is_tenant_scoped(self) -> bool:
        """A non-public row that reaches a league (so a tenant can own it)."""
        return not self.is_public and self.tenant != "global"


@lru_cache(maxsize=1)
def rows() -> tuple[Row, ...]:
    """Every matrix row, in file order."""
    parsed, errors = _checker().parse_matrix(MATRIX.read_text(encoding="utf-8"))
    if errors:  # pragma: no cover -- the CI guard owns the failure
        raise ValueError("; ".join(errors))
    return tuple(
        Row(label=label, tenant=tenant, visibility=visibility, reason=reason)
        for label, (tenant, visibility, reason) in parsed.items()
    )


def non_public_rows() -> tuple[Row, ...]:
    """Rows that are not fully public (``non-public`` and ``mixed``)."""
    return tuple(row for row in rows() if not row.is_public)


def league_rows() -> tuple[Row, ...]:
    """Non-public rows that reach a league: the isolation parameters."""
    return tuple(row for row in non_public_rows() if row.is_tenant_scoped)


def skipped_rows() -> dict[str, str]:
    """Rows the suite does not parameterise, with the reason it may not.

    That is every public row (read by everyone) and every non-public row with
    no league on it (no tenant boundary to test). League-scoped rows without a
    case are not listed here: they are proved by a case or explained by
    ``cases.skip_reason`` (31 of the 39 tenant-scoped rows today). The matrix
    is 71 model rows in a 108-line file.
    """
    skipped = {}
    for row in rows():
        if row.is_public:
            skipped[row.label] = "public: read by everyone, no tenant boundary"
        elif not row.is_tenant_scoped:
            detail = f" ({row.reason})" if row.reason else ""
            skipped[row.label] = (
                "platform-scoped: tenant path 'global', no league on the row" + detail
            )
    return skipped
