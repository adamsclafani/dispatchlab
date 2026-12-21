"""A simulated day as an interactive map: a time slider over the day, with drivers moving
along their legs, their plans and the orders' states at each moment.

The day is rebuilt from the simulation's event log (:func:`dispatchlab.sim.build_replay`)
and drawn by a small script shipped with the package (``replay.js``), on a folium map.
Lines are straight, between stops.
"""

import json
from collections.abc import Sequence
from importlib import resources
from typing import Any

import folium
from branca.element import MacroElement
from folium.template import Template

from dispatchlab.models import Problem
from dispatchlab.sim.replay import Event, Point, Replay, build_replay
from dispatchlab.viz.maps import PALETTE, TILES, UNASSIGNED_COLOR, LatLon, base_map, fit

REFUSED_COLOR = "#991b1b"
"""Rejected and missed orders."""


def replay_map(
    problem: Problem,
    log: Sequence[Event],
    *,
    tiles: str = TILES,
    attribution: str | None = None,
) -> folium.Map:
    """Draw the day ``log`` records on ``problem`` (tiles as for
    :func:`dispatchlab.viz.route_map`).

    Raises ``ValueError`` if the log does not belong to the problem.
    """
    replay = build_replay(problem, log)
    fmap = base_map(problem.is_planar, tiles, attribution)
    data = _payload(problem, replay)
    fit(fmap, [(p[0], p[1]) for p in data["places"]])
    _ReplayScript(data).add_to(fmap)
    return fmap


class _ReplayScript(MacroElement):
    _template = Template(
        """
        {% macro header(this, kwargs) %}
            <style>{{ this.css }}</style>
        {% endmacro %}
        {% macro script(this, kwargs) %}
            {{ this.js }}
            dispatchlabReplay({{ this._parent.get_name() }}, {{ this.data }});
        {% endmacro %}
        """
    )

    def __init__(self, data: dict[str, Any]) -> None:
        super().__init__()
        self._name = "DispatchlabReplay"
        files = resources.files("dispatchlab.viz")
        self.css = files.joinpath("replay.css").read_text(encoding="utf-8")
        self.js = files.joinpath("replay.js").read_text(encoding="utf-8")
        self.data = _script_json(data)


def _script_json(data: Any) -> str:
    """JSON that is safe inside a ``<script>`` element."""
    return (
        json.dumps(data, separators=(",", ":"))
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )


def _payload(problem: Problem, replay: Replay) -> dict[str, Any]:
    planar = problem.is_planar

    def at(point: Point) -> LatLon:
        a, b = point
        # Leaflet's plane takes (y, x), like (lat, lon).
        return (round(b, 6), round(a, 6)) if planar else (round(a, 6), round(b, 6))

    def time(t: float) -> float:
        return round(t, 3)

    position = {d.id: k for k, d in enumerate(replay.drivers)}
    return {
        "name": problem.name,
        "planar": planar,
        "start": time(replay.start),
        "end": time(replay.end),
        "colors": {"open": UNASSIGNED_COLOR, "refused": REFUSED_COLOR},
        "places": [at(p.point) for p in replay.places],
        "labels": [p.label for p in replay.places],
        "drivers": [
            {
                "id": d.id,
                "color": PALETTE[k % len(PALETTE)],
                "start": d.start,
                "end": d.end,
                "frames": [[time(f.t), *at(f.point), f.status, f.place] for f in d.keyframes],
                "plans": [[time(t), list(plan)] for t, plan in d.plans],
            }
            for k, d in enumerate(replay.drivers)
        ],
        "stops": [
            [[time(s.t), s.status, position.get(s.driver or "", -1)] for s in states]
            for states in replay.stops
        ],
        "decisions": [
            {
                "t": time(d.t),
                "trigger": d.trigger,
                "solver": str(d.info.get("solver", "")),
                "accepted": list(d.accepted),
                "rejected": list(d.rejected),
            }
            for d in replay.decisions
        ],
        "events": [[time(e.t), e.event] for e in replay.events],
    }
