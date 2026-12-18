"""Seeded generator for realistic last-mile instances around a city center.

Pickups cluster around a few hubs (stores, restaurants, micro-depots) with some spread
across the city; deliveries are spread uniformly over a disk. Drivers start from one
central depot with staggered shifts and a mandatory mid-shift break, and the fleet is a
mix of bikes, cars and vans. A share of orders can be released during the day for
dynamic scenarios.

The same configuration and seed always produce the same problem.
"""

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from dispatchlab.models import Problem

KM_PER_DEG_LAT = 110.574
KM_PER_DEG_LON_AT_EQUATOR = 111.320


@dataclass(frozen=True)
class VehicleType:
    name: str
    weight_kg: float
    volume_m3: float
    share: float
    """Relative frequency in the fleet."""


DEFAULT_FLEET = (
    VehicleType("bike", 40, 0.25, 0.3),
    VehicleType("car", 250, 1.5, 0.4),
    VehicleType("van", 800, 6.0, 0.3),
)


@dataclass(frozen=True)
class CityConfig:
    """Generator settings. Times are in minutes or hours, as named; distances in km."""

    n_orders: int = 60
    n_drivers: int = 10
    center_lat: float = 52.3676
    center_lon: float = 4.9041
    radius_km: float = 6.0
    n_hubs: int = 6
    hub_spread_km: float = 0.3
    hub_share: float = 0.8
    """Fraction of pickups located at hubs; the rest are anywhere in the city."""
    horizon_h: float = 10.0
    shift_h: float = 8.0
    pickup_window_min: tuple[float, float] = (30, 90)
    delivery_window_min: tuple[float, float] = (60, 180)
    service_min: tuple[float, float] = (1, 5)
    weight_kg: tuple[float, float] = (0.5, 25)
    break_min: float = 30
    dynamic_share: float = 0.0
    """Fraction of orders that become known during the day instead of at t = 0."""
    fleet: tuple[VehicleType, ...] = field(default=DEFAULT_FLEET)

    def __post_init__(self) -> None:
        if self.n_orders < 0 or self.n_drivers < 1 or self.n_hubs < 1:
            raise ValueError("need n_orders >= 0, n_drivers >= 1 and n_hubs >= 1")
        if not 0 < self.shift_h <= self.horizon_h:
            raise ValueError("shift_h must be positive and at most horizon_h")
        if not (0 <= self.hub_share <= 1 and 0 <= self.dynamic_share <= 1):
            raise ValueError("hub_share and dynamic_share must be between 0 and 1")
        if self.radius_km <= 0 or not self.fleet:
            raise ValueError("radius_km must be positive and the fleet non-empty")
        for lo, hi in (self.pickup_window_min, self.delivery_window_min, self.service_min):
            if not 0 <= lo <= hi:
                raise ValueError("ranges must satisfy 0 <= low <= high")


def generate_city(config: CityConfig, seed: int) -> Problem:
    rng = np.random.default_rng(seed)
    return Problem.model_validate(
        {
            "name": f"city-{config.n_orders}o-{config.n_drivers}d-s{seed}",
            "orders": _orders(config, rng),
            **_fleet(config, rng),
        }
    )


def _point(config: CityConfig, dx_km: float, dy_km: float) -> dict[str, float]:
    lat = config.center_lat + dy_km / KM_PER_DEG_LAT
    km_per_deg_lon = KM_PER_DEG_LON_AT_EQUATOR * math.cos(math.radians(config.center_lat))
    lon = config.center_lon + dx_km / km_per_deg_lon
    return {"lat": round(lat, 6), "lon": round(lon, 6)}


def _in_disk(rng: np.random.Generator, radius: float) -> tuple[float, float]:
    r = radius * math.sqrt(rng.random())
    theta = 2 * math.pi * rng.random()
    return r * math.cos(theta), r * math.sin(theta)


def _orders(config: CityConfig, rng: np.random.Generator) -> list[dict[str, Any]]:
    hubs = [_in_disk(rng, 0.7 * config.radius_km) for _ in range(config.n_hubs)]
    latest_ready = max(0.0, (config.horizon_h - 3) * 3600)
    orders: list[dict[str, Any]] = []
    for k in range(config.n_orders):
        if rng.random() < config.hub_share:
            hx, hy = hubs[int(rng.integers(len(hubs)))]
            px, py = rng.normal(hx, config.hub_spread_km), rng.normal(hy, config.hub_spread_km)
        else:
            px, py = _in_disk(rng, config.radius_km)
        dx, dy = _in_disk(rng, config.radius_km)

        ready = round(rng.uniform(0, latest_ready))
        pickup_end = ready + round(60 * rng.uniform(*config.pickup_window_min))
        delivery_end = max(
            ready + round(60 * rng.uniform(*config.delivery_window_min)),
            pickup_end + 15 * 60,
        )
        release = 0
        if rng.random() < config.dynamic_share:
            release = round(rng.uniform(max(0, ready - 2 * 3600), ready))
        weight = round(rng.uniform(*config.weight_kg), 1)
        orders.append(
            {
                "id": f"o{k + 1:03d}",
                "pickup": _point(config, px, py),
                "delivery": _point(config, dx, dy),
                "pickup_window": {"start": ready, "end": pickup_end},
                "delivery_window": {"start": ready, "end": delivery_end},
                "pickup_service_time": round(60 * rng.uniform(*config.service_min)),
                "delivery_service_time": round(60 * rng.uniform(*config.service_min)),
                "load": {
                    "weight_kg": weight,
                    "volume_m3": round(weight * rng.uniform(0.002, 0.01), 3),
                },
                "release_time": release,
            }
        )
    return orders


def _fleet(config: CityConfig, rng: np.random.Generator) -> dict[str, list[dict[str, Any]]]:
    shares = np.array([t.share for t in config.fleet], dtype=float)
    types = rng.choice(len(config.fleet), size=config.n_drivers, p=shares / shares.sum())
    depot = _point(config, 0.0, 0.0)
    shift = config.shift_h * 3600
    latest_start_quarters = int((config.horizon_h - config.shift_h) * 4)
    vehicles, drivers = [], []
    for k, t in enumerate(types):
        vtype = config.fleet[int(t)]
        vid, did = f"{vtype.name}-{k + 1:02d}", f"d{k + 1:02d}"
        start = 900 * int(rng.integers(0, latest_start_quarters + 1))
        breaks = []
        if config.shift_h > 6 and config.break_min > 0:
            window = {"start": start + 3.5 * 3600, "end": start + 5 * 3600}
            breaks.append({"window": window, "duration": 60 * config.break_min})
        vehicles.append(
            {"id": vid, "capacity": {"weight_kg": vtype.weight_kg, "volume_m3": vtype.volume_m3}}
        )
        drivers.append(
            {
                "id": did,
                "vehicle_id": vid,
                "start_location": depot,
                "shift": {"start": start, "end": start + shift},
                "breaks": breaks,
            }
        )
    return {"vehicles": vehicles, "drivers": drivers}
