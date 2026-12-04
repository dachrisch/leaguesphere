"""The self-service write views, grouped by the data they touch."""

from .assignment import AddAssignmentView, MyAssignmentsView, UnassignGameOfficialView
from .claim import ClaimGameOfficialView
from .dffl import DfflGameDeleteView
from .external import (
    ExternalGameDeleteView,
    ExternalGameEditView,
    ExternalGameMultiAddView,
)

__all__ = [
    "AddAssignmentView",
    "ClaimGameOfficialView",
    "DfflGameDeleteView",
    "ExternalGameDeleteView",
    "ExternalGameEditView",
    "ExternalGameMultiAddView",
    "MyAssignmentsView",
    "UnassignGameOfficialView",
]
