"""Server limits and options, read from ``DISPATCHLAB_*`` environment variables."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, fields

ENV_PREFIX = "DISPATCHLAB_"


@dataclass(frozen=True, slots=True)
class Settings:
    """Limits that keep one request from taking over the server.

    Each field can be set with an environment variable named after it, for example
    ``DISPATCHLAB_MAX_ORDERS=500``. Times are in seconds.
    """

    max_body_bytes: int = 10 * 2**20
    """Larger request bodies are refused with 413."""
    max_orders: int = 2000
    max_drivers: int = 500
    default_time_limit: float = 5.0
    """Solver time limit when a request does not give one."""
    max_time_limit: float = 30.0
    """Largest time limit ``POST /solve`` accepts."""
    solve_timeout: float = 60.0
    """``POST /solve`` answers 504 if the solve has not finished by then."""
    solve_workers: int = 2
    """Synchronous solves that run at the same time; others wait for a free worker."""
    max_job_time_limit: float = 600.0
    """Largest time limit ``POST /jobs`` accepts."""
    job_workers: int = 1
    max_active_jobs: int = 32
    """Queued plus running jobs; more are refused with 429."""
    keep_finished_jobs: int = 100
    """Finished jobs kept for ``GET /jobs/{id}``; the oldest are dropped first."""
    osrm_url: str | None = None
    """OSRM server, e.g. ``http://osrm:5000``: road geometry on maps, and road travel
    matrices for requests with ``"travel": {"matrix": "osrm"}``."""

    def __post_init__(self) -> None:
        for f in fields(self):
            value = getattr(self, f.name)
            if isinstance(value, int | float) and not value > 0:
                raise ValueError(f"{f.name} must be positive, got {value}")
        if self.default_time_limit > min(self.max_time_limit, self.max_job_time_limit):
            raise ValueError("default_time_limit is above a maximum time limit")

    @classmethod
    def from_env(cls, environ: Mapping[str, str] = os.environ) -> "Settings":
        values: dict[str, object] = {}
        for f in fields(cls):
            name = ENV_PREFIX + f.name.upper()
            raw = environ.get(name)
            if raw is None:
                continue
            try:
                if f.type is int:
                    values[f.name] = int(raw)
                elif f.type is float:
                    values[f.name] = float(raw)
                else:
                    values[f.name] = raw or None
            except ValueError:
                raise ValueError(f"{name}: expected a number, got {raw!r}") from None
        return cls(**values)  # type: ignore[arg-type]
