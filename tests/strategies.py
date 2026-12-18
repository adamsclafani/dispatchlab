"""Hypothesis strategies for random problems and the solutions built on them."""

from typing import Any

from hypothesis import strategies as st

from dispatchlab.instance import Instance
from tests.helpers import driver, line_instance, order


@st.composite
def random_instances(draw: st.DrawFn, *, max_orders: int = 7, max_drivers: int = 3) -> Instance:
    """Small random line instances: mixed windows, loads, shifts and breaks."""
    orders: list[dict[str, Any]] = []
    for k in range(draw(st.integers(1, max_orders))):
        # Windows are mostly loose enough to be served, with occasional tight ones.
        pw_start = draw(st.integers(0, 3000))
        pw_end = pw_start + draw(st.sampled_from([0, 300, 1500, 4000, 8000]))
        dw_start = pw_start + draw(st.integers(0, 2000))
        dw_end = dw_start + draw(st.sampled_from([0, 600, 2000, 5000, 9000]))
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
    for k in range(draw(st.integers(1, max_drivers))):
        start = draw(st.integers(0, 1000))
        end = start + draw(st.integers(2000, 15000))
        breaks = []
        for _ in range(draw(st.integers(0, 2))):
            a = draw(st.integers(start, end))
            breaks.append((a, draw(st.integers(a, end)), draw(st.integers(1, 600))))
        drivers.append(
            driver(f"d{k}", depot=draw(st.integers(0, 20)) / 10, shift=(start, end), breaks=breaks)
        )
    return line_instance(orders, drivers)
