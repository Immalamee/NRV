from __future__ import annotations

import hashlib
import json
import math
import threading
import time
from dataclasses import asdict, dataclass
from typing import Any

import requests

from app.config import STORAGE_ROOT
from app.services.nuclear_utils import Nucleus, parse_nucleus

AMU_MEV = 931.49410242
AME_DIR = STORAGE_ROOT / "external" / "ame2020"
AME_PATH = AME_DIR / "mass_1.mas20.txt"
AME_SOURCE_PATH = AME_DIR / "source.json"
AME_OFFICIAL_URL = "https://www-nds.iaea.org/amdc/ame2020/mass_1.mas20.txt"
_LOCK = threading.RLock()
_CACHE: dict[tuple[int, int], "MassRecord"] | None = None


@dataclass(frozen=True)
class MassRecord:
    z: int
    n: int
    a: int
    symbol: str
    mass_excess_kev: float | None
    mass_excess_unc_kev: float | None
    binding_per_a_kev: float | None
    atomic_mass_u: float | None
    atomic_mass_unc_u: float | None
    estimated: bool

    @property
    def compact(self) -> str:
        return "n" if self.z == 0 and self.a == 1 else f"{self.a}{self.symbol}"

    def as_dict(self) -> dict[str, Any]:
        return {**asdict(self), "compact": self.compact}


def _number(field: str) -> tuple[float | None, bool]:
    raw = str(field or "").strip()
    if not raw or "*" in raw:
        return None, False
    estimated = "#" in raw
    raw = raw.replace("#", ".")
    try:
        return float(raw), estimated
    except ValueError:
        return None, estimated


def _parse_line(line: str) -> MassRecord | None:
    if len(line) < 120:
        return None
    try:
        n = int(line[4:9])
        z = int(line[9:14])
        a = int(line[14:19])
    except ValueError:
        return None
    symbol = line[20:23].strip()
    if not symbol or a <= 0 or n + z != a:
        return None
    mass_excess, estimated_me = _number(line[28:42])
    mass_excess_unc, _ = _number(line[42:54])
    binding, estimated_be = _number(line[54:67])
    mass_int, _ = _number(line[106:109])
    mass_micro, estimated_am = _number(line[110:123])
    mass_unc_micro, _ = _number(line[123:135])
    atomic_mass = None if mass_int is None or mass_micro is None else mass_int + mass_micro / 1_000_000.0
    atomic_unc = None if mass_unc_micro is None else mass_unc_micro / 1_000_000.0
    return MassRecord(
        z=z,
        n=n,
        a=a,
        symbol=symbol,
        mass_excess_kev=mass_excess,
        mass_excess_unc_kev=mass_excess_unc,
        binding_per_a_kev=binding,
        atomic_mass_u=atomic_mass,
        atomic_mass_unc_u=atomic_unc,
        estimated=bool(estimated_me or estimated_be or estimated_am),
    )


def _load() -> dict[tuple[int, int], MassRecord]:
    global _CACHE
    with _LOCK:
        if _CACHE is not None:
            return _CACHE
        records: dict[tuple[int, int], MassRecord] = {}
        if AME_PATH.exists():
            for line in AME_PATH.read_text(encoding="utf-8", errors="replace").splitlines():
                record = _parse_line(line)
                if record:
                    records[(record.z, record.a)] = record
        _CACHE = records
        return records


def clear_cache() -> None:
    global _CACHE
    with _LOCK:
        _CACHE = None


def lookup_mass(value: str | Nucleus) -> MassRecord | None:
    nucleus = value if isinstance(value, Nucleus) else parse_nucleus(value)
    if not nucleus:
        return None
    return _load().get((nucleus.z, nucleus.a))


def table_summary() -> dict[str, Any]:
    records = _load()
    measured = sum(1 for item in records.values() if not item.estimated)
    sha = hashlib.sha256(AME_PATH.read_bytes()).hexdigest() if AME_PATH.exists() else None
    source = {}
    if AME_SOURCE_PATH.exists():
        try:
            source = json.loads(AME_SOURCE_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            source = {}
    return {
        "available": bool(records),
        "records": len(records),
        "non_estimated_records": measured,
        "estimated_records": len(records) - measured,
        "path": str(AME_PATH),
        "sha256": sha,
        "source": source
        or {
            "evaluation": "AME2020",
            "official_url": AME_OFFICIAL_URL,
            "citation": "M. Wang et al., Chinese Physics C 45, 030003 (2021)",
            "bundled_copy": True,
        },
    }


def sync_mass_table(timeout: float = 45.0) -> dict[str, Any]:
    AME_DIR.mkdir(parents=True, exist_ok=True)
    response = requests.get(AME_OFFICIAL_URL, timeout=timeout, headers={"User-Agent": "NRV/1.0"})
    response.raise_for_status()
    content = response.content
    header = b"".join(content[:4000].split())
    rows = content.decode("utf-8", errors="replace").splitlines()
    if b"ATOMICMASS" not in header or sum(_parse_line(line) is not None for line in rows) < 3000:
        raise ValueError(
            "The downloaded file does not look like an AME2020 table. / Полученный файл не похож на таблицу AME2020."
        )
    temp = AME_PATH.with_suffix(".tmp")
    temp.write_bytes(content)
    temp.replace(AME_PATH)
    meta = {
        "evaluation": "AME2020",
        "official_url": AME_OFFICIAL_URL,
        "downloaded_at": int(time.time()),
        "sha256": hashlib.sha256(content).hexdigest(),
        "citation": "M. Wang et al., Chinese Physics C 45, 030003 (2021)",
    }
    AME_SOURCE_PATH.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    clear_cache()
    return table_summary()


def masses_for(values: list[str]) -> tuple[list[MassRecord], list[str]]:
    records: list[MassRecord] = []
    missing: list[str] = []
    for value in values:
        record = lookup_mass(value)
        if record and record.atomic_mass_u is not None:
            records.append(record)
        else:
            missing.append(value)
    return records, missing


def q_from_atomic_masses(reactants: list[str], products: list[str]) -> dict[str, Any] | None:
    left, left_missing = masses_for(reactants)
    right, right_missing = masses_for(products)
    missing = left_missing + right_missing
    if missing:
        return None
    left_mass = sum(float(item.atomic_mass_u) for item in left if item.atomic_mass_u is not None)
    right_mass = sum(float(item.atomic_mass_u) for item in right if item.atomic_mass_u is not None)
    uncertainty_u = math.sqrt(sum(float(item.atomic_mass_unc_u or 0.0) ** 2 for item in left + right))
    return {
        "q_value_mev": (left_mass - right_mass) * AMU_MEV,
        "uncertainty_mev": uncertainty_u * AMU_MEV,
        "reactant_mass_u": left_mass,
        "product_mass_u": right_mass,
        "reactant_records": [item.as_dict() for item in left],
        "product_records": [item.as_dict() for item in right],
        "contains_estimated_mass": any(item.estimated for item in left + right),
    }


def nuclide_chart(
    *, z_min: int = 0, z_max: int = 118, include_estimated: bool = True, nrv1_display: bool = False
) -> dict[str, Any]:
    from app.services.chart_decay import enrich, index, metadata, nrv1_map

    palette, palette_source = nrv1_map() if nrv1_display else (None, None)
    records = []
    masses = _load()
    if not masses:
        raise ValueError(
            "AME2020 mass table unavailable. Install the reference data or synchronize the mass table."
        )
    from app.services.nuclide_reference import previews

    groups = previews() if nrv1_display else {}
    decay_index = index()
    for item in masses.values():
        if item.z < z_min or item.z > z_max:
            continue
        if palette is not None:
            bands = palette.get(f"{item.z}:{item.a}")
            if bands is None:
                continue
        elif not include_estimated and item.estimated:
            continue
        records.append(
            {
                "z": item.z,
                "n": item.n,
                "a": item.a,
                "symbol": item.symbol,
                "compact": item.compact,
                "estimated": item.estimated,
                **enrich(item.z, item.a, local_index=decay_index),
                "mass_excess_kev": item.mass_excess_kev,
                "binding_per_a_kev": item.binding_per_a_kev,
            }
        )
        if states := groups.get(f"{item.z}-{item.a}"):
            records[-1]["isomers"] = states
        if palette is not None:
            records[-1].update(
                decay_segments=[dict(category=color, weight=weight) for color, weight in bands],
                decay_schematic=len(bands) > 1,
                decay_display_source=palette_source["name"],
            )
    records.sort(key=lambda x: (x["z"], x["n"]))
    return {"items": records, "count": len(records), "source": table_summary().get("source"), **metadata()}
