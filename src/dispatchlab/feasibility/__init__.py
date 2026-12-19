"""Solution validation with human-readable violation reports."""

from dispatchlab.feasibility.checker import Cost, FeasibilityReport, check_solution
from dispatchlab.feasibility.incremental import IncrementalEvaluator, RouteState
from dispatchlab.feasibility.schedule import (
    BreakVisit,
    RouteEvaluator,
    RouteSchedule,
    Visit,
    break_start,
)
from dispatchlab.feasibility.violations import Violation, ViolationKind

__all__ = [
    "BreakVisit",
    "Cost",
    "FeasibilityReport",
    "IncrementalEvaluator",
    "RouteEvaluator",
    "RouteSchedule",
    "RouteState",
    "Violation",
    "ViolationKind",
    "Visit",
    "break_start",
    "check_solution",
]
