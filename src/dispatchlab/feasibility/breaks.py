"""Flexible break placement: the timing of a leg with breaks on it.

Under the flexible policy a break may be taken anywhere on a leg between two points of
a route: at the point the driver leaves, partway through the drive (the driver pulls
over), or while waiting at the next point before service. A driver leaving at ``t``
who takes breaks ``b`` to ``e - 1`` (in order of window start) on a leg of travel
time ``tau``:

* starts each break as early as it can: break ``b`` at ``max(t, a_b)``, each later one
  at the later of the end of the break before it and its own window start ``a_k``;
* drives whenever it is not on a break, so it is ready for service at the next point
  at ``max(end of the last break, t + tau + total break length)``.

Starting a break earlier on the same leg never makes anything later, so the only
choice that matters is which leg each break goes on. A route is feasible if some
choice keeps every stop, break and the shift end on time; the scheduler and the
incremental evaluator search over the choices by keeping, for each point and each
number of breaks taken, the earliest time service there can end (a *label*).

The break starts have a closed form: break ``k`` starts at
``max(t + P_k, K_k)``, where ``P_k`` is the length of the breaks before it on the leg
and ``K_k`` the earliest it could start if the driver were free from the start of time.
:class:`BreakTable` stores both, per pair ``(b, e)``, so a leg costs O(1).

Breaks still pending when the driver reaches its end depot are allowed only if they
can still be taken one after another after the return, each inside its window.
"""

from collections.abc import Sequence

from dispatchlab.models.primitives import EPS

BreakSpec = tuple[float, float, float]
"""A break as (window start, window end, duration)."""

INF = float("inf")


class BreakTable:
    """Per-driver constants for legs that take breaks ``b`` to ``e - 1``.

    ``specs`` are the driver's breaks in the order they are taken (by window start).
    For ``0 <= b <= e <= n``:

    * ``span[b][e]``: their total length;
    * ``floor[b][e]``: the earliest they can all be over, whenever the driver leaves
      (``-inf`` when ``e == b``);
    * ``limit[b][e]``: the latest departure from which they can all start inside their
      windows (``inf`` when ``e == b``, ``-inf`` when no departure can);
    * ``alive[b]``: ``limit[b][n]``, the latest time from which every break still
      pending can be taken. A label later than that can never be completed.
    """

    __slots__ = ("alive", "earliest", "floor", "limit", "n", "offset", "span", "specs")

    def __init__(self, specs: Sequence[BreakSpec]) -> None:
        self.specs = tuple(specs)
        n = self.n = len(specs)
        self.span = [[0.0] * (n + 1) for _ in range(n + 1)]
        self.floor = [[-INF] * (n + 1) for _ in range(n + 1)]
        self.limit = [[INF] * (n + 1) for _ in range(n + 1)]
        self.offset = [[0.0] * (n + 1) for _ in range(n + 1)]
        """``offset[b][k]``: length of breaks ``b`` to ``k - 1`` (``P_k`` for a leg from b)."""
        self.earliest = [[-INF] * (n + 1) for _ in range(n + 1)]
        """``earliest[b][k]``: ``K_k``, the earliest break ``k`` can start on a leg from b."""
        for b in range(n + 1):
            done, length, limit = -INF, 0.0, INF
            for e in range(b + 1, n + 1):
                a, close, d = specs[e - 1]
                start = max(done, a)  # K for break e - 1
                self.offset[b][e - 1] = length
                self.earliest[b][e - 1] = start
                if start > close + EPS:
                    limit = -INF
                limit = min(limit, close - length)
                done = start + d
                length += d
                self.span[b][e] = length
                self.floor[b][e] = done
                self.limit[b][e] = limit
        self.alive = [self.limit[b][n] for b in range(n + 1)]

    def ready(self, t: float, travel: float, b: int, e: int) -> float:
        """When a driver leaving at ``t`` and taking breaks ``b`` to ``e - 1`` on a leg of
        ``travel`` is ready for service at the next point. Windows are not checked."""
        if e == b:
            return t + travel
        x = t + travel + self.span[b][e]
        f = self.floor[b][e]
        return f if f > x else x

    def starts(self, t: float, b: int, e: int) -> list[float]:
        """When breaks ``b`` to ``e - 1`` start on a leg left at ``t``."""
        return [max(t + self.offset[b][k], self.earliest[b][k]) for k in range(b, e)]

    def arrival(self, t: float, travel: float, b: int, e: int) -> float:
        """When the driver reaches the next point. It drives whenever it is not on a
        break, so breaks that start after it arrives are taken there, waiting."""
        here, left = t, travel
        for k, start in zip(range(b, e), self.starts(t, b, e), strict=True):
            if left <= start - here:
                break
            left -= start - here
            here = start + self.specs[k][2]
        return here + left


def advance(  # noqa: PLR0917 - hot path: positional arguments, no max() calls
    table: BreakTable,
    labels: Sequence[float],
    travel: float,
    ready: float,
    due: float,
    service: float,
    shift_end: float | None,
) -> tuple[list[float], list[int]]:
    """Labels at the next point, given the labels at the current one.

    ``labels[b]`` is the earliest time service at the current point ends with ``b``
    breaks taken, or ``inf``. The next point is a stop (``ready``, ``due`` and
    ``service`` apply) or, when ``shift_end`` is given, the end depot, where the label is
    the arrival. Also returns, for each label, the number of breaks taken before the leg
    (``-1`` if none): on ties, the most, so breaks go on the earliest legs.
    """
    n = table.n
    new = [INF] * (n + 1)
    pred = [-1] * (n + 1)
    span, floor, limit, alive = table.span, table.floor, table.limit, table.alive
    for b in range(n, -1, -1):
        t = labels[b]
        if t == INF:
            continue
        span_b, floor_b, limit_b = span[b], floor[b], limit[b]
        for e in range(b, n + 1):
            if e == b:
                x = t + travel
            else:
                if t > limit_b[e] + EPS:
                    break  # this break, and so every later one, would start too late
                x = t + travel + span_b[e]
                f = floor_b[e]
                x = f if f > x else x
            if shift_end is None:
                x = ready if ready > x else x
                if x > due + EPS:
                    break  # taking more breaks on this leg only makes it later
                x += service
            elif x > shift_end + EPS:
                break
            if x > alive[e] + EPS:
                continue  # a break still pending could no longer be taken
            if x < new[e]:
                new[e] = x
                pred[e] = b
    return new, pred


def step(  # noqa: PLR0917 - hot path: positional arguments, no max() calls
    table: BreakTable,
    labels: Sequence[float],
    travel: float,
    ready: float,
    due: float,
    service: float,
    shift_end: float | None,
) -> list[float] | None:
    """:func:`advance` without predecessors, for the incremental evaluator: the labels
    at the next point, or ``None`` if none is feasible."""
    n = table.n
    if n == 1:
        return _step_one(table, labels, travel, ready, due, service, shift_end)
    new = [INF] * (n + 1)
    found = False
    span, floor, limit, alive = table.span, table.floor, table.limit, table.alive
    for b in range(n + 1):
        t = labels[b]
        if t == INF:
            continue
        span_b, floor_b, limit_b = span[b], floor[b], limit[b]
        for e in range(b, n + 1):
            if e == b:
                x = t + travel
            else:
                if t > limit_b[e] + EPS:
                    break
                x = t + travel + span_b[e]
                f = floor_b[e]
                x = f if f > x else x
            if shift_end is None:
                x = ready if ready > x else x
                if x > due + EPS:
                    break
                x += service
            elif x > shift_end + EPS:
                break
            if x > alive[e] + EPS:
                continue
            if x < new[e]:
                new[e] = x
                found = True
    return new if found else None


def _step_one(  # noqa: PLR0912, PLR0917 - unrolled hot path
    table: BreakTable,
    labels: Sequence[float],
    travel: float,
    ready: float,
    due: float,
    service: float,
    shift_end: float | None,
) -> list[float] | None:
    """:func:`step` for a driver with one break, unrolled: the common case."""
    t0, t1 = labels
    x0 = x1 = INF
    if t0 != INF:
        for e in (0, 1):
            if e == 0:
                x = t0 + travel
            elif t0 > table.limit[0][1] + EPS:
                break
            else:
                x = t0 + travel + table.span[0][1]
                f = table.floor[0][1]
                x = f if f > x else x
            if shift_end is None:
                x = ready if ready > x else x
                if x > due + EPS:
                    break
                x += service
            elif x > shift_end + EPS:
                break
            if e == 0:
                if x <= table.alive[0] + EPS:
                    x0 = x
            else:
                x1 = x
    if t1 != INF:
        x = t1 + travel
        if shift_end is None:
            x = ready if ready > x else x
            x = x + service if x <= due + EPS else INF
        elif x > shift_end + EPS:
            x = INF
        x1 = x if x < x1 else x1
    if x0 == INF and x1 == INF:
        return None
    return [x0, x1]


def latest(  # noqa: PLR0917
    table: BreakTable,
    later: Sequence[float],
    travel: float,
    ready: float,
    due: float,
    service: float,
    *,
    to_end: bool,
) -> list[float]:
    """The inverse of :func:`advance`: latest service ends at the current point.

    ``later[e]`` is the latest time service at the next point may end (the arrival, for
    the end depot) with ``e`` breaks taken for the rest of the route to stay feasible,
    or ``-inf``. Returns the same for the current point, per number of breaks taken.
    """
    n = table.n
    span, floor, limit = table.span, table.floor, table.limit
    out = [-INF] * (n + 1)
    for b in range(n + 1):
        best = -INF
        for e in range(b, n + 1):
            y = later[e]
            if y == -INF:
                continue
            if not to_end:
                y = min(due, y - service)
                if ready > y:
                    continue
            if e == b:
                x = y - travel
            else:
                if floor[b][e] > y:
                    continue
                x = min(y - travel - span[b][e], limit[b][e])
            best = max(best, x)
        out[b] = best
    return out


def end_limits(table: BreakTable, shift_end: float) -> list[float]:
    """Latest arrival at the end depot per number of breaks taken (see :func:`latest`)."""
    return [min(shift_end, alive) for alive in table.alive]


Leg = tuple[float, float, float, float]
"""A leg as (travel time, ready, due, service) of the point it leads to; for the end
depot the last three are ignored."""


def place(
    table: BreakTable, labels: Sequence[float], legs: Sequence[Leg], shift_end: float
) -> list[int]:
    """Breaks taken by the end of each leg, by the rule of the flexible policy.

    ``labels`` are the labels at the start of the first leg, and the last leg goes to the
    end depot. The placement is the one that gets the driver back earliest, ties going
    to the most breaks taken early. If every placement fails at some point, only the
    legs before the last point some placement reaches are returned: the list is then
    shorter than ``legs``.
    """
    last = len(legs)
    preds: list[list[int]] = []
    for m, (travel, ready, due, service) in enumerate(legs, start=1):
        end = shift_end if m == last else None
        new, pred = advance(table, labels, travel, ready, due, service, end)
        if min(new) == INF:
            break
        labels = new
        preds.append(pred)
    e = min(range(table.n, -1, -1), key=labels.__getitem__)  # ties: the most breaks
    plan = [0] * len(preds)
    for m in range(len(preds), 0, -1):
        plan[m - 1] = e
        e = preds[m - 1][e]
    return plan


def fallback(table: BreakTable, t: float, b: int, leg: Leg, *, to_end: bool) -> int:
    """Breaks taken by the end of a leg left at ``t`` with ``b`` taken, once every
    placement has failed: a break goes on the leg only if postponing it past the point
    the leg leads to would make it, or a break behind it, start too late."""
    travel, ready, _, service = leg
    e = b
    while e < table.n:
        done = table.ready(t, travel, b, e)
        if not to_end:
            done = max(done, ready) + service
        if can_postpone(table.specs, e, done):
            break
        e += 1
    return e


def can_postpone(breaks: Sequence[BreakSpec], first: int, done: float) -> bool:
    """Whether break ``first`` can wait for the next stop, where service ends at ``done``.

    Breaks are taken in order, so the breaks behind it wait too. Taken in turn from
    ``done``, each must start inside its window. A break whose window opens at or after
    the time it is reached starts at its window start either way, and so does every
    break after it, so the check stops there.
    """
    for k in range(first, len(breaks)):
        window_start, window_end, length = breaks[k]
        if done <= window_start:
            return True
        if done > window_end + EPS:
            return False
        done += length
    return True
