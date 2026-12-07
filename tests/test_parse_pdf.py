import csv
from pathlib import Path

import pytest

from ingest.parse_pdf import LayoutError, parse_cell, parse_pdf

FIXTURES = Path(__file__).parent / "fixtures"


def _fmt(v):
    return "" if v is None else f"{v:g}"


def _load_expected(name):
    with (FIXTURES / name).open(newline="") as fh:
        return [tuple(r.values()) for r in csv.DictReader(fh)]


def _actual(result):
    return [
        (str(c.page), c.province, c.lgu, c.area, c.psgc_code, c.product, c.brand, c.raw_text, _fmt(c.price_min), _fmt(c.price_max))
        for c in result.cells
    ]


LGU_PTT = "lgu:PETRON,SHELL,CALTEX,PHOENIX,TOTAL,FLYING V,SEAOIL,PTT,INDEPENDENT:overall,common"
LGU_JETTI = "lgu:PETRON,SHELL,CALTEX,PHOENIX,TOTAL,FLYING V,SEAOIL,JETTI,INDEPENDENT:overall,common"
AREA = "area:PETRON,SHELL,CALTEX,PHOENIX,TOTAL,FLYING V,SEAOIL,PTT,INDEPENDENT:overall,common"

# Expected CSVs were checked against the PDF three ways: every Cebu row's numbers
# against `pdftotext -layout` (same order), every row's brand values against DOE's
# own OVERALL range, and blocks read by eye. Differences were pdftotext line splits.
# (fixture pdf, expected csv, layout, number of Cebu areas, what the file exercises)
CASES = [
    ("doe_visayas_2026-11-17.pdf", "expected_2026-11-17_cebu.csv", LGU_JETTI, 13),  # stray Aklan/Boracay on every page
    ("doe_visayas_2023-04-11.pdf", "expected_2023-04-11_cebu.csv", AREA, 13),  # banners, label overflow, top-aligned provinces
    ("doe_visayas_2026-02-24.pdf", "expected_2026-02-24_cebu.csv", LGU_PTT, 13),  # last border drawn in pieces
    ("doe_visayas_2026-05-19.pdf", "expected_2026-05-19_cebu.csv", LGU_JETTI, 14),  # scrambled COMMON header, "row col" helpers
    ("doe_visayas_2026-05-26.pdf", "expected_2026-05-26_cebu.csv", LGU_JETTI, 14),  # Cebu span solved locally
    ("doe_visayas_2026-06-30.pdf", "expected_2026-06-30_cebu.csv", LGU_JETTI, 13),  # Talisay City next to Biliran
    ("doe_visayas_2026-12-01.pdf", "expected_2026-12-01_cebu.csv", LGU_JETTI, 12),  # labels sharing letters across pages
]


@pytest.mark.parametrize("pdf,expected,layout,n_lgus", CASES)
def test_fixture_matches_expected(pdf, expected, layout, n_lgus):
    path = FIXTURES / pdf
    if not path.exists():
        pytest.skip(f"{pdf} is missing; run `uv run python -m ingest.cli fixtures` to fetch it")
    result = parse_pdf(path)
    assert result.layout_version == layout
    assert _actual(result) == _load_expected(expected)
    assert len({c.lgu for c in result.cells}) == n_lgus


def test_known_value_2026_11_17():
    path = FIXTURES / "doe_visayas_2026-11-17.pdf"
    if not path.exists():
        pytest.skip("fixture pdf missing")
    result = parse_pdf(path)
    assert result.monitoring_period == "November 17-23, 2026"
    cell = {(c.lgu, c.product, c.brand): c for c in result.cells}
    # Centered under SHELL in the PDF (x 195.9-211.6; SHELL header center 203.7).
    shell = cell[("Cebu City", "RON 91", "SHELL")]
    assert (shell.raw_text, shell.price_min, shell.price_max) == ("76.1 - 76.5", 76.1, 76.5)
    assert ("Cebu City", "RON 91", "PETRON") not in cell
    # A stray "Aklan" label prints on every page; it must never become a province of Cebu rows.
    assert {c.province for c in result.cells} == {"Cebu"}
    assert "Bohol" in result.provinces and result.provinces.count("Aklan") == 1


def test_shared_letters_are_not_strays_2026_12_01():
    # "Cebu City" (page 2) and "Catarman" (page 3) start with a "C" at the same spot, as do
    # the "a"s of "Mandaue City" and "Bacolod City". Those letters must not be dropped as strays.
    path = FIXTURES / "doe_visayas_2026-12-01.pdf"
    if not path.exists():
        pytest.skip("fixture pdf missing")
    lgus = {c.lgu for c in parse_pdf(path).cells}
    assert {"Cebu City", "Mandaue City"} <= lgus


@pytest.mark.parametrize("text,expected", [
    ("70.70", (70.7, 70.7)),
    ("76.1 - 76.5", (76.1, 76.5)),
    ("72.6 - 72.91", (72.6, 72.91)),
    ("72 -  79.99", (72.0, 79.99)),
    ("85.90 -", (85.9, None)),
    ("- 75", (None, 75.0)),
])
def test_parse_cell(text, expected):
    assert parse_cell(text) == expected


@pytest.mark.parametrize("text", ["abc", "70.7 70.8", "", "7O.70"])
def test_parse_cell_rejects_junk(text):
    with pytest.raises(LayoutError):
        parse_cell(text)


def test_parse_cell_thousands_separator():
    assert parse_cell("79.50 - 8,777.05") == (79.5, 8777.05)
    assert parse_cell("69 - ( 74.25)") == (69.0, 74.25)


@pytest.mark.parametrize("raw,empty", [("-", True), ("0", True), ("0.00", True), ("0 - 0", True), ("- -", True), ("0 -", True),
                                       ("70.70", False), ("10.5", False), ("0.5", False)])
def test_is_empty(raw, empty):
    from ingest.parse_pdf import _is_empty
    assert _is_empty(raw) is empty


class _FakeDoc:
    """Rows of one block, each 10 units tall on one page, and its city labels."""

    def __init__(self, products, labels):
        from ingest.parse_pdf import _Row
        self.rows = [_Row(p, 0, 10 * i + 5, 10 * i, 10 * i + 10) for i, p in enumerate(products)]
        self._labels = labels

    def labels(self, column):
        return [(s, t, 1, 10.0) for s, t in self._labels]


def test_label_reprinted_in_one_block_is_kept():
    from ingest.parse_pdf import _assign_lgus
    doc = _FakeDoc(["RON 95", "RON 91", "DIESEL"], [(15, "Naga City"), (16, "Naga City")])
    notes = []
    assert _assign_lgus(doc, [[0, 1, 2]], notes) == ["Naga City"]
    assert notes


def test_two_places_in_one_block_fail():
    # Block A lost its last products and block B its first, so the product order
    # never restarts and the rows read as one block with two different labels.
    from ingest.parse_pdf import _assign_lgus
    doc = _FakeDoc(["RON 91", "DIESEL", "DIESEL PLUS", "KEROSENE"], [(10, "Naga City"), (30, "Talisay City")])
    with pytest.raises(LayoutError, match="share one block"):
        _assign_lgus(doc, [[0, 1, 2, 3]], [])
