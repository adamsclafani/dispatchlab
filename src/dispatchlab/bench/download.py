"""Download and unpack benchmark instance sets, verifying each archive's checksum."""

import hashlib
import io
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

_SINTEF = "https://www.sintef.no/contentassets/1338af68996841d3922bc8e87adc430c"


@dataclass(frozen=True)
class Dataset:
    name: str
    url: str
    sha256: str


DATASETS: dict[str, Dataset] = {
    d.name: d
    for d in [
        Dataset(
            "li-lim-100",
            f"{_SINTEF}/pdp_100.zip",
            "d106694e9e18cebc32b63c322e1000620238392c1b9d98d92de82ef7e4b43cd9",
        ),
        Dataset(
            "li-lim-200",
            f"{_SINTEF}/pdp_200.zip",
            "0d83737d8ede85b83ac4ec2d162479794d091e915cc921c0912ee9739e5de4d9",
        ),
        Dataset(
            "li-lim-400",
            f"{_SINTEF}/pdp_400.zip",
            "32942a790aebaff0a05e056bd78a3837e926891360229c065b3afeccd1636347",
        ),
        Dataset(
            "li-lim-600",
            f"{_SINTEF}/pdp_600.zip",
            "315dcfbf582fdade4bb978758c1a1ccbfb93bdf9b092efb3cc017194f113bd8f",
        ),
        Dataset(
            "li-lim-800",
            f"{_SINTEF}/pdptw800.zip",
            "a137c29515ec0d5567382129b15d28710298f4551abd2c39a441198093397ea4",
        ),
        Dataset(
            "li-lim-1000",
            f"{_SINTEF}/pdptw1000.zip",
            "9975f6bd429785e220839fc01cb9138c49c98148970d8a76de34dab6ed3028fc",
        ),
    ]
}


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "dispatchlab-benchmarks"})
    with urllib.request.urlopen(request, timeout=60) as response:
        data: bytes = response.read()
    return data


def extract_instances(archive: bytes, sha256: str, dest: Path) -> list[Path]:
    """Verify ``archive`` and write its ``.txt`` files, flattened, into ``dest``."""
    digest = hashlib.sha256(archive).hexdigest()
    if digest != sha256:
        raise ValueError(f"checksum mismatch: expected {sha256}, got {digest}")
    dest.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    with zipfile.ZipFile(io.BytesIO(archive)) as zf:
        for info in zf.infolist():
            # Keep only the file name: never trust directory parts inside an archive.
            name = PurePosixPath(info.filename).name
            if info.is_dir() or not name.lower().endswith(".txt"):
                continue
            target = dest / name.lower()
            target.write_bytes(zf.read(info))
            written.append(target)
    return sorted(written)


def download(name: str, root: Path) -> list[Path]:
    """Download dataset ``name`` into ``root / name``. Returns the instance files."""
    try:
        dataset = DATASETS[name]
    except KeyError:
        raise ValueError(f"unknown dataset {name!r}; choose from: {', '.join(DATASETS)}") from None
    return extract_instances(fetch(dataset.url), dataset.sha256, root / name)
