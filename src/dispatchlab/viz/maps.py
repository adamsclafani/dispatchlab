"""Route maps as interactive HTML, drawn with folium.

Each route gets its own color and layer, with numbered stops (filled for pickups,
outlined for deliveries) and its depots. Popups show the planned times, the time
window and the load from the feasibility report, and any violation at that stop.
Unassigned orders are drawn in gray in a layer of their own.
"""

from collections import defaultdict
from collections.abc import Sequence
from html import escape
from typing import Protocol
from urllib.parse import urlsplit

import folium

from dispatchlab.feasibility import check_solution
from dispatchlab.feasibility.export import (
    ReportSummary,
    ScheduleSummary,
    VisitSummary,
    summarize,
)
from dispatchlab.feasibility.violations import clock, duration
from dispatchlab.instance import Instance
from dispatchlab.models import (
    AnyLocation,
    Driver,
    Order,
    Problem,
    Solution,
    Stop,
    StopKind,
    TimeWindow,
)

LatLon = tuple[float, float]

PALETTE = (
    "#2563eb",
    "#dc2626",
    "#059669",
    "#d97706",
    "#7c3aed",
    "#db2777",
    "#0891b2",
    "#65a30d",
    "#9333ea",
    "#ea580c",
    "#0f766e",
    "#be123c",
)
"""Route colors, reused in order when there are more routes."""

UNASSIGNED_COLOR = "#6b7280"

TILES = "OpenStreetMap.HOT"
"""Background map for lat/lon problems. OpenStreetMap's own tile servers refuse pages
opened from a file, and CARTO's now need a key; the Humanitarian style, hosted by
OpenStreetMap France, works for both."""


class Geometry(Protocol):
    """Turns the stops of a route into the line drawn for it."""

    def path(self, points: Sequence[LatLon]) -> list[LatLon]: ...


class StraightLines:
    def path(self, points: Sequence[LatLon]) -> list[LatLon]:
        return list(points)


def route_map(
    instance: Instance,
    solution: Solution,
    *,
    geometry: Geometry | None = None,
    report: ReportSummary | None = None,
    tiles: str = TILES,
    attribution: str | None = None,
) -> folium.Map:
    """Draw ``solution``. The report is computed when not given.

    Lat/lon problems are drawn on ``tiles`` (a folium tile name, or a URL template with
    ``{z}/{x}/{y}``, credited with ``attribution`` or its host name); x/y problems on a
    blank plane with straight lines, whatever ``geometry`` says.
    """
    if report is None:
        report = summarize(instance, check_solution(instance, solution))
    builder = _MapBuilder(instance.problem, solution, report, geometry, (tiles, attribution))
    return builder.build()


def base_map(planar: bool, tiles: str = TILES, attribution: str | None = None) -> folium.Map:
    """An empty map: ``tiles`` for lat/lon problems (credited with ``attribution`` or
    the tile server's host name), a blank plane for x/y problems."""
    fmap = folium.Map(tiles=None, crs="Simple" if planar else "EPSG3857", control_scale=not planar)
    if not planar:
        if attribution is None and "{z}" in tiles:
            attribution = f"Map tiles: {urlsplit(tiles).netloc}"
        folium.TileLayer(tiles, attr=attribution, name="Map", control=False).add_to(fmap)
    return fmap


def fit(fmap: folium.Map, points: Sequence[LatLon]) -> None:
    """Zoom ``fmap`` to show every point."""
    if points:
        lats = [p[0] for p in points]
        lons = [p[1] for p in points]
        fmap.fit_bounds([(min(lats), min(lons)), (max(lats), max(lons))], padding=(30, 30))


class _MapBuilder:
    def __init__(
        self,
        problem: Problem,
        solution: Solution,
        report: ReportSummary,
        geometry: Geometry | None,
        tiles: tuple[str, str | None],
    ) -> None:
        self.problem = problem
        self.solution = solution
        self.report = report
        self.planar = problem.is_planar
        self.tiles = tiles
        self.geometry = StraightLines() if self.planar or geometry is None else geometry
        self.orders = {o.id: o for o in problem.orders}
        self.assigned = solution.assigned_order_ids()
        self.points: list[LatLon] = []
        self.problems_at: dict[tuple[str | None, int | None], list[str]] = defaultdict(list)
        for v in report.violations:
            self.problems_at[v.driver_id, v.stop_index].append(v.message)

    def build(self) -> folium.Map:
        fmap = base_map(self.planar, *self.tiles)
        schedules = {s.driver_id: s for s in self.report.schedules}
        drivers = {d.id: d for d in self.problem.drivers}
        routes = [r for r in self.solution.routes if r.stops and r.driver_id in drivers]
        for k, route in enumerate(routes):
            group = self._route(
                drivers[route.driver_id],
                [s for s in route.stops if s.order_id in self.orders],
                schedules.get(route.driver_id),
                PALETTE[k % len(PALETTE)],
            )
            group.add_to(fmap)
        self._unassigned().add_to(fmap)
        folium.LayerControl(collapsed=False).add_to(fmap)
        fmap.get_root().html.add_child(folium.Element(self._summary()))  # type: ignore[attr-defined]
        fit(fmap, self.points)
        return fmap

    def _at(self, location: AnyLocation) -> LatLon:
        a, b = location.coords()
        # Leaflet's plane takes (y, x), like (lat, lon).
        point = (b, a) if self.planar else (a, b)
        self.points.append(point)
        return point

    def _route(
        self,
        driver: Driver,
        stops: Sequence[Stop],
        schedule: ScheduleSummary | None,
        color: str,
    ) -> folium.FeatureGroup:
        label = f"{driver.id}: {len(stops)} stops"
        if schedule is not None:
            label += f", {self._distance(schedule.distance)}"
        group = folium.FeatureGroup(name=escape(label))

        start, end = self._at(driver.start_location), self._at(driver.return_location)
        locations = [start]
        for k, stop in enumerate(stops):
            order = self.orders[stop.order_id]
            pickup = stop.kind is StopKind.PICKUP
            point = self._at(order.pickup if pickup else order.delivery)
            locations.append(point)
            visit = schedule.visits[k] if schedule is not None else None
            folium.Marker(
                point,
                icon=_number_icon(k + 1, color, filled=pickup),
                tooltip=escape(f"{k + 1}. {order.id} {stop.kind.value}"),
                popup=folium.Popup(
                    self._stop_popup(k, order, stop.kind, visit, driver.id), max_width=320
                ),
            ).add_to(group)
        locations.append(end)

        folium.PolyLine(self.geometry.path(locations), color=color, weight=4, opacity=0.8).add_to(
            group
        )
        depot_popup = folium.Popup(self._depot_popup(driver, schedule), max_width=320)
        folium.Marker(
            start,
            icon=_depot_icon(color),
            tooltip=escape(f"{driver.id} depot"),
            popup=depot_popup,
        ).add_to(group)
        if end != start:
            folium.Marker(
                end, icon=_depot_icon(color), tooltip=escape(f"{driver.id} end depot")
            ).add_to(group)
        return group

    def _unassigned(self) -> folium.FeatureGroup:
        missing = [o for o in self.problem.orders if o.id not in self.assigned]
        group = folium.FeatureGroup(name=f"Unassigned: {len(missing)}")
        for order in missing:
            pickup, delivery = self._at(order.pickup), self._at(order.delivery)
            popup = _lines(
                [
                    f"<b>{escape(order.id)}</b> (unassigned)",
                    f"Pickup window {self._window(order.pickup_window)}",
                    f"Delivery window {self._window(order.delivery_window)}",
                    escape(_load(order.load.weight_kg, order.load.volume_m3)),
                ]
            )
            folium.PolyLine(
                [pickup, delivery], color=UNASSIGNED_COLOR, weight=2, dash_array="6 6"
            ).add_to(group)
            for point, kind in ((pickup, "pickup"), (delivery, "delivery")):
                folium.CircleMarker(
                    point,
                    radius=6,
                    color=UNASSIGNED_COLOR,
                    fill=True,
                    fill_opacity=0.9 if kind == "pickup" else 0.1,
                    tooltip=escape(f"{order.id} {kind} (unassigned)"),
                    popup=folium.Popup(popup, max_width=320),
                ).add_to(group)
        return group

    def _stop_popup(
        self,
        k: int,
        order: Order,
        kind: StopKind,
        visit: VisitSummary | None,
        driver_id: str,
    ) -> str:
        lines = [f"<b>{k + 1}. {escape(order.id)} {kind.value}</b> ({escape(driver_id)})"]
        if visit is not None:
            timing = f"Arrive {self._time(visit.arrival)}, start {self._time(visit.start)}"
            if visit.start > visit.arrival:
                timing += f" (waits {self._span(visit.start - visit.arrival)})"
            lines.append(timing)
            lines.append(f"Window {self._window(visit.window)}")
            lines.append(escape("On board after: " + _load(visit.weight_kg, visit.volume_m3)))
        else:
            window = order.pickup_window if kind is StopKind.PICKUP else order.delivery_window
            lines.append(f"Window {self._window(window)}")
        lines += [f"&#9888; {escape(m)}" for m in self.problems_at[driver_id, k]]
        return _lines(lines)

    def _depot_popup(self, driver: Driver, schedule: ScheduleSummary | None) -> str:
        lines = [
            f"<b>{escape(driver.id)}</b> ({escape(driver.vehicle_id)})",
            f"Shift {self._window(driver.shift)}",
        ]
        if schedule is not None:
            lines.append(
                f"Leaves {self._time(schedule.start_time)}, back {self._time(schedule.end_arrival)}"
            )
            lines += [
                f"Break {self._span_of(b.start, b.end)} after stop {b.after_stop}"
                for b in schedule.breaks
            ]
        lines += [f"&#9888; {escape(m)}" for m in self.problems_at[driver.id, None]]
        return _lines(lines)

    def _summary(self) -> str:
        r = self.report
        n = len(self.problem.orders)
        assigned = sum(o.id in self.assigned for o in self.problem.orders)
        status = "feasible" if r.feasible else f"{len(r.violations)} violations"
        return (
            '<div style="position: fixed; bottom: 56px; left: 12px; z-index: 1000; '
            "background: white; padding: 8px 12px; border-radius: 6px; "
            'box-shadow: 0 1px 4px rgba(0,0,0,.3); font: 13px/1.5 sans-serif;">'
            f"<b>{escape(self.problem.name)}</b><br>"
            f"{assigned} of {n} orders on {_plural(r.cost.vehicles_used, 'route')}, "
            f"{self._distance(r.cost.distance)}, {status}<br>"
            '<span style="color:#555">Filled: pickup &middot; outlined: delivery &middot; '
            "gray: unassigned</span></div>"
        )

    def _time(self, t: float) -> str:
        return f"{t:.1f}" if self.planar else clock(t)

    def _span(self, t: float) -> str:
        return f"{t:.1f}" if self.planar else duration(t)

    def _window(self, window: TimeWindow) -> str:
        return self._span_of(window.start, window.end)

    def _span_of(self, start: float, end: float) -> str:
        return f"{self._time(start)}&ndash;{self._time(end)}"

    def _distance(self, d: float) -> str:
        return f"{d:.1f}" if self.planar else f"{d / 1000:.1f} km"


def _plural(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def _lines(lines: Sequence[str]) -> str:
    return '<div style="font: 13px/1.5 sans-serif">' + "<br>".join(lines) + "</div>"


def _load(weight: float, volume: float) -> str:
    return f"{weight:g} kg, {volume:g} m\u00b3"


def _number_icon(n: int, color: str, *, filled: bool) -> folium.DivIcon:
    background, text = (color, "white") if filled else ("white", color)
    return folium.DivIcon(
        html=(
            f'<div style="width: 22px; height: 22px; border-radius: 50%; '
            f"background: {background}; color: {text}; border: 2px solid {color}; "
            "font: bold 11px/22px sans-serif; text-align: center; "
            f'box-sizing: border-box; line-height: 18px;">{n}</div>'
        ),
        icon_size=(22, 22),
        icon_anchor=(11, 11),
    )


def _depot_icon(color: str) -> folium.DivIcon:
    return folium.DivIcon(
        html=(
            f'<div style="width: 20px; height: 20px; background: {color}; '
            'border: 2px solid white; box-shadow: 0 0 2px rgba(0,0,0,.6);"></div>'
        ),
        icon_size=(20, 20),
        icon_anchor=(10, 10),
    )
