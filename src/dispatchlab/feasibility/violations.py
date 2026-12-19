"""Violation records and the formatting helpers used in their messages."""

from dataclasses import dataclass
from enum import StrEnum


class ViolationKind(StrEnum):
    # Structural: the solution does not describe a valid assignment.
    UNKNOWN_DRIVER = "unknown_driver"
    UNKNOWN_ORDER = "unknown_order"
    DUPLICATE = "duplicate"
    INCOMPLETE_ORDER = "incomplete_order"
    SPLIT_ORDER = "split_order"
    UNACCOUNTED_ORDER = "unaccounted_order"
    ASSIGNED_AND_UNASSIGNED = "assigned_and_unassigned"
    # Constraints: the routes are well formed but break a rule.
    PRECEDENCE = "precedence"
    TIME_WINDOW = "time_window"
    CAPACITY_WEIGHT = "capacity_weight"
    CAPACITY_VOLUME = "capacity_volume"
    SHIFT_END = "shift_end"
    BREAK_MISSED = "break_missed"
    WRONG_DRIVER = "wrong_driver"


@dataclass(frozen=True, slots=True)
class Violation:
    """One broken rule, with enough context to find and explain it.

    ``amount`` is the size of the violation in the natural unit of its kind: seconds for
    time-based kinds, kilograms or cubic meters for capacity.
    """

    kind: ViolationKind
    message: str
    driver_id: str | None = None
    order_id: str | None = None
    stop_index: int | None = None
    amount: float | None = None


def clock(t: float) -> str:
    """Format seconds since the horizon start as ``HH:MM`` (rounded down to the minute)."""
    minutes = int(t // 60)
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def duration(seconds: float) -> str:
    """Format a duration for a message, e.g. ``45 s``, ``12.5 min`` or ``2.1 h``."""
    if seconds < 60:
        return f"{seconds:.0f} s"
    if seconds < 3600:
        return f"{seconds / 60:.1f} min"
    return f"{seconds / 3600:.1f} h"
