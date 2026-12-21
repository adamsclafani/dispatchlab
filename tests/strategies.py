"""Hypothesis strategies for random problems and the solutions built on them."""

import random
from collections.abc import Sequence
from typing import Any

from hypothesis import strategies as st

from dispatchlab.feasibility import IncrementalEvaluator
from dispatchlab.instance import Instance
from dispatchlab.models import BreakPolicy
from tests.helpers import driver, line_instance, order


def takeable(breaks: list[tuple[int, int, int]]) -> bool:
    """Whether breaks (window start, window end, duration) can be taken one after another,
    in order of window start, each starting inside its window."""
    done = 0
    for a, b, length in sorted(breaks, key=lambda brk: brk[0]):
        done = max(done, a)
        if done > b:
            return False
        done += length
    return True


@st.composite
def random_instances(
    draw: st.DrawFn,
    *,
    max_orders: int = 7,
    min_drivers: int = 1,
    max_drivers: int = 3,
    loose: bool = False,
    pinned: bool = False,
    policies: Sequence[BreakPolicy] = ("flexible", "earliest"),
) -> Instance:
    """Small random line instances: mixed windows, loads, shifts and breaks.

    With ``loose``, windows and shifts are wide, so most routes and moves are feasible.
    With ``pinned``, some orders may only be served by one given driver. The break
    policy is drawn from ``policies``.
    """
    pickup_widths = [4000, 8000] if loose else [0, 300, 1500, 4000, 8000]
    delivery_widths = [9000, 20000] if loose else [0, 600, 2000, 5000, 9000]
    shift_lengths = st.integers(20000, 30000) if loose else st.integers(2000, 15000)
    orders: list[dict[str, Any]] = []
    for k in range(draw(st.integers(1, max_orders))):
        # Windows are mostly loose enough to be served, with occasional tight ones.
        pw_start = draw(st.integers(0, 3000))
        pw_end = pw_start + draw(st.sampled_from(pickup_widths))
        dw_start = pw_start + draw(st.integers(0, 2000))
        dw_end = dw_start + draw(st.sampled_from(delivery_widths))
        orders.append(
            order(
                f"o{k}",
                draw(st.integers(0, 20)) / 10,
                draw(st.integers(0, 20)) / 10,
                pw=(pw_start, pw_end),
                dw=(dw_start, dw_end),
                pickup_service_time=draw(st.integers(0, 300)),
                delivery_service_time=draw(st.integers(0, 300)),
                load={"weight_kg": draw(st.integers(0, 80)), "volume_m3": draw(st.integers(0, 6))},
                release_time=draw(st.integers(0, pw_end)),
            )
        )
    drivers: list[dict[str, Any]] = []
    for k in range(draw(st.integers(min_drivers, max_drivers))):
        start = draw(st.integers(0, 1000))
        end = start + draw(shift_lengths)
        breaks: list[tuple[int, int, int]] = []
        for _ in range(draw(st.integers(0, 2))):
            a = draw(st.integers(start, end))
            brk = (a, draw(st.integers(a, end)), draw(st.integers(1, 600)))
            if takeable([*breaks, brk]):  # the model rejects the others
                breaks.append(brk)
        drivers.append(
            driver(f"d{k}", depot=draw(st.integers(0, 20)) / 10, shift=(start, end), breaks=breaks)
        )
    if pinned:
        for o in orders:
            pin = draw(st.integers(-len(drivers), len(drivers) - 1))  # about half pinned
            if pin >= 0:
                o["driver_id"] = drivers[pin]["id"]
    return line_instance(orders, drivers, break_policy=draw(st.sampled_from(policies)))


def random_routes(instance: Instance, rnd: random.Random) -> list[list[int]]:
    """A random feasible solution: each order at a random feasible place, or unassigned.

    Unlike greedy, this spreads orders over many routes, so operators that work across
    routes get something to do.
    """
    idx = instance.nodes
    ev = IncrementalEvaluator(instance)
    states = [ev.route(r, []) for r in range(idx.n_drivers)]
    orders = list(range(idx.n_orders))
    rnd.shuffle(orders)
    for o in orders:
        p, d = idx.pickup(o), idx.delivery(o)
        # Pick the driver first, so long routes do not attract every order.
        options = {r: [(i, j) for _, i, j in s.pair_insertions(p, d)] for r, s in enumerate(states)}
        drivers = [r for r, places in options.items() if places]
        if drivers:
            r = rnd.choice(drivers)
            i, j = rnd.choice(options[r])
            route = states[r].route
            states[r] = ev.route(r, [*route[:i], p, *route[i:j], d, *route[j:]])
    return [s.route for s in states]
