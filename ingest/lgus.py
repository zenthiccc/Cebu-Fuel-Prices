"""Match DOE's city/municipality labels to the Cebu PSGC reference list (dbt seeds)."""

from __future__ import annotations

import csv
import re
from functools import cache
from pathlib import Path

SEEDS = Path(__file__).resolve().parent.parent / "dbt" / "seeds"


def normalize(name: str) -> str:
    """'City of Bogo', 'Bogo City', 'BOGO' -> 'bogo'; 'Sta. Fe' -> 'santafe'; 'Daan Bantayan' -> 'daanbantayan'."""
    s = " ".join(name.lower().split())
    s = re.sub(r"\bsta\.?\s*", "santa ", s)
    s = re.sub(r"\bsto\.?\s*", "santo ", s)
    s = re.sub(r"^city of\s+", "", s)
    s = re.sub(r"\s+city$", "", s)
    s = re.sub(r"\s*\(.*\)$", "", s)
    return re.sub(r"[^a-z0-9]", "", s)


@cache
def cebu_lookup() -> dict[str, tuple[str, str]]:
    """normalized name -> (psgc_code, area_name), including aliases.

    area_name is the place DOE reports on: usually the city/municipality itself,
    sometimes a barangay (lgu_aliases.csv), in which case psgc_code is its LGU's.
    """
    out: dict[str, tuple[str, str]] = {}
    with (SEEDS / "cebu_lgus.csv").open(newline="") as fh:
        for r in csv.DictReader(fh):
            for n in (r["lgu_name"], r["psgc_name"]):
                out[normalize(n)] = (r["psgc_code"], r["lgu_name"])
    alias_path = SEEDS / "lgu_aliases.csv"
    if alias_path.exists():
        with alias_path.open(newline="") as fh:
            for r in csv.DictReader(fh):
                out[normalize(r["alias"])] = (r["psgc_code"], r["area_name"])
    return out


def match_cebu_lgu(label: str) -> tuple[str, str] | None:
    return cebu_lookup().get(normalize(label))


@cache
def _provinces_by_name() -> dict[str, frozenset[str]]:
    out: dict[str, set[str]] = {}
    with (SEEDS / "visayas_lgus.csv").open(newline="") as fh:
        for r in csv.DictReader(fh):
            if r["province_name"] != "Cebu":
                out.setdefault(normalize(r["psgc_name"]), set()).add(r["province_name"])
    return {k: frozenset(v) for k, v in out.items()}


def other_provinces_with(label: str) -> frozenset[str]:
    """Visayas provinces other than Cebu that have a city/municipality of this name."""
    return _provinces_by_name().get(normalize(label), frozenset())
