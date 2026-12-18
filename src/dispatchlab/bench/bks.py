"""Best known solutions for benchmark instances, shipped as CSV files in ``bench/data``."""

import csv
from dataclasses import dataclass
from functools import cache
from importlib.resources import files


@dataclass(frozen=True, slots=True)
class BestKnown:
    instance: str
    vehicles: int
    distance: float
    reference: str


@cache
def best_known() -> dict[str, BestKnown]:
    """All known results by instance name (lowercase)."""
    out: dict[str, BestKnown] = {}
    for entry in files("dispatchlab.bench.data").iterdir():
        if not entry.name.endswith("_bks.csv"):
            continue
        lines = [ln for ln in entry.read_text(encoding="utf-8").splitlines() if ln[:1] != "#"]
        for row in csv.DictReader(lines):
            name = row["instance"].lower()
            out[name] = BestKnown(
                name, int(row["vehicles"]), float(row["distance"]), row["reference"]
            )
    return out
