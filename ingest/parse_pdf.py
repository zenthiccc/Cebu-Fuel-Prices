"""Parse a DOE Visayas pump-price PDF into Cebu price cells.

A file is parsed only if its layout is recognized; anything else raises
LayoutError (PLAN.md gotcha 4: fail loudly, never guess).

Layout family "lgu" (March 2024 onward, Excel/Sheets exports):
    PROVINCE | CITY/MUNICIPALITY | PRODUCT | brand columns | OVERALL RANGE | [COMMON]
    one 7-row block per city/municipality; names centered in merged cells.
    The brand list changes over time (PTT became JETTI in 2026), so columns are
    read from each page's header row. layout_version records the column set,
    for example "lgu:PETRON,SHELL,...,JETTI,INDEPENDENT:overall,common".

How labels are placed (PLAN.md gotchas 1-3):
- Column boundaries are the vertical cell borders between neighbouring header
  words. Words are built per column, so text never merges across a border.
- Product rows across all pages form one sequence of 7-row blocks; a block or a
  province can run across a page break.
- Labels are placed in "row space": a label's position is a fractional row
  index, interpolated between the product rows on its page. Excel centers a
  merged cell's text on the whole merged range, so
    * a city/municipality label sits on row 3 of its 7-row block;
    * a province label sits at (first_row + last_row) / 2 of its span, so each
      span's end follows from its start and its label, and must land on a block
      boundary. If it doesn't, the file fails.
- A stray copy of page 1's first labels ("Aklan", "Boracay") prints on every
  later page at the same coordinates; those characters are dropped.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber

from .lgus import match_cebu_lgu, normalize, other_provinces_with

PRODUCTS = ["RON 100", "RON 97", "RON 95", "RON 91", "DIESEL", "DIESEL PLUS", "KEROSENE"]
N = len(PRODUCTS)
# Letter-spaced text ("K E R O S ENE") splits into words, so match products without spaces.
_PRODUCT_KEYS = {p.replace(" ", ""): p for p in PRODUCTS}

KNOWN_BRANDS = ["PETRON", "SHELL", "CALTEX", "PHOENIX", "TOTAL", "FLYING V", "SEAOIL", "PTT", "JETTI", "INDEPENDENT"]
_HEADER_WORDS = {
    "PROVINCE": "PROVINCE",
    "PRODUCT": "PRODUCT",
    "FLYING": "FLYING V",
    "OVERALL": "OVERALL",
    "COMMON": "COMMON",
    **{b: b for b in KNOWN_BRANDS if " " not in b},
}
VALUE_COLUMNS_AFTER = "PRODUCT"

TARGET_PROVINCE = "cebu"
ROW_SNAP = 0.75  # rows; how far a solved province boundary may sit from a block boundary

_NUM = r"\d+(?:\.\d+)?"
_CELL = re.compile(rf"^(?:(?P<a>{_NUM})\s*(?:-\s*(?P<b>{_NUM})?)?|-\s*(?P<c>{_NUM}))$")


class LayoutError(ValueError):
    """The file doesn't look like any layout we have a parser for, or breaks its rules."""


@dataclass(frozen=True)
class PriceCell:
    page: int
    province: str
    lgu: str  # label as printed
    area: str  # canonical name of the place (seeds: cebu_lgus, lgu_aliases)
    psgc_code: str
    product: str
    brand: str  # a brand column, or OVERALL / COMMON
    raw_text: str
    price_min: float | None
    price_max: float | None


@dataclass
class ParseResult:
    layout_version: str
    monitoring_period: str | None  # "November 17-23, 2026" from the last page, if printed
    cells: list[PriceCell] = field(default_factory=list)
    provinces: list[str] = field(default_factory=list)  # every province, in order
    notes: list[str] = field(default_factory=list)


def parse_cell(text: str) -> tuple[float | None, float | None]:
    """'70.70' -> (70.7, 70.7); '76.1 - 76.5' -> (76.1, 76.5); '85.90 -' -> (85.9, None); '- 75' -> (None, 75.0).

    Parentheses around a number ('69 - ( 74.25)', seen in March-April 2024) and
    thousands separators are dropped. Out-of-range values are flagged downstream, not here.
    """
    t = re.sub(r"\(\s*(" + _NUM + r")\s*\)", r"\1", text)
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t)  # '8,777.05' (a typo in the source, kept as printed)
    t = " ".join(t.split())
    m = _CELL.match(t)
    if not m:
        raise LayoutError(f"unparseable cell {text!r}")
    if m["c"] is not None:
        return None, float(m["c"])
    a = float(m["a"])
    if m["b"] is not None:
        return a, float(m["b"])
    if "-" in t:
        return a, None
    return a, a


def _reclaim_label_overflow(line: list[dict], lgu_words: list[dict]) -> str | None:
    """'Kabankalan C|ityRON 91': a label too wide for its cell spills into PRODUCT.

    If the product line matches once a few leading letters are dropped, give those
    letters back to the label word on the same line and return the product.
    """
    first = line[0]
    for k in range(1, 7):
        rest = _product(first["text"][k:] + "".join(w["text"] for w in line[1:]))
        if rest is not None and first["text"][:k].isalpha():
            same = [w for w in lgu_words if abs(_cy(w) - _cy(first)) < 1.5]
            if not same:
                return None
            tail = max(same, key=lambda w: w["x1"])
            tail["text"] += first["text"][:k]
            return rest
    return None


def _is_empty(raw: str) -> bool:
    """Empty cells print as nothing, a bare dash (layout "area", every empty OVERALL) or 0 (late 2023)."""
    t = raw.replace(" ", "")
    return t in ("", "-", "--") or re.fullmatch(r"(0+(\.0+)?)?-?(0+(\.0+)?)?", t) is not None


def _product(text: str) -> str | None:
    """'RON 91' -> 'RON 91'; 'DIESEL PLU' (the S overflowed into the next column) -> 'DIESEL PLUS'."""
    key = text.replace(" ", "")
    if key in _PRODUCT_KEYS:
        return _PRODUCT_KEYS[key]
    if len(key) >= 8:
        hits = [p for k, p in _PRODUCT_KEYS.items() if k.startswith(key)]
        if len(hits) == 1:
            return hits[0]
    return None


# ---------------------------------------------------------------- geometry helpers

def _lines(words: list[dict], tol: float = 2.0) -> list[list[dict]]:
    """Group words into lines by their top coordinate."""
    out: list[list[dict]] = []
    for w in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if out and abs(out[-1][0]["top"] - w["top"]) <= tol:
            out[-1].append(w)
        else:
            out.append([w])
    return [sorted(line, key=lambda w: w["x0"]) for line in out]


def _text(words: list[dict]) -> str:
    return " ".join(w["text"] for w in words)


def _cx(o: dict) -> float:
    return (o["x0"] + o["x1"]) / 2


def _cy(o: dict) -> float:
    return (o["top"] + o["bottom"]) / 2


def _line_cy(line: list[dict]) -> float:
    return sum(_cy(w) for w in line) / len(line)


def _cluster(values: list[float], tol: float = 2.5) -> list[float]:
    out: list[float] = []
    for v in sorted(values):
        if out and v - out[-1] <= tol:
            continue
        out.append(v)
    return out


def _v_edges(page) -> list[dict]:
    return [e for e in page.edges if e["orientation"] == "v" and e["bottom"] - e["top"] > 3.0]


def _h_edges(page) -> list[dict]:
    return [e for e in page.edges if e["orientation"] == "h" and e["x1"] - e["x0"] > 3.0]


def _char_key(c: dict) -> tuple:
    return (c["text"], round(c["x0"], 1), round(c["top"], 1))


# ---------------------------------------------------------------- header and columns

@dataclass
class _Columns:
    names: list[str]  # left to right
    bounds: list[float]  # len(names) + 1 x positions

    def of(self, x: float) -> str | None:
        for i, name in enumerate(self.names):
            if self.bounds[i] <= x < self.bounds[i + 1]:
                return name
        return None

    def left(self, name: str) -> float:
        return self.bounds[self.names.index(name)]

    def right(self, name: str) -> float:
        return self.bounds[self.names.index(name) + 1]

    @property
    def value_columns(self) -> list[str]:
        return self.names[self.names.index(VALUE_COLUMNS_AFTER) + 1:]

    @property
    def brands(self) -> list[str]:
        return [n for n in self.names if n in KNOWN_BRANDS]

    family: str = "lgu"

    def signature(self) -> str:
        extras = [n.lower() for n in ("OVERALL", "COMMON") if n in self.names]
        return f"{self.family}:{','.join(self.brands)}:{','.join(extras)}"


def _header_key(text: str) -> str | None:
    if text.startswith("CITY/") or text == "CITY":
        return "LGU"
    return _HEADER_WORDS.get(text)


def _find_header(page, words: list[dict]) -> tuple[list[dict], float] | None:
    """The header row's words and the y of its bottom border, or None."""
    for a in (w for w in words if w["text"] in ("PROVINCE", "AREA")):
        hs = _cluster([e["top"] for e in _h_edges(page) if e["x0"] <= a["x0"] and e["x1"] >= a["x1"]], 0.5)
        above = [y for y in hs if y <= _cy(a)]
        below = [y for y in hs if y >= _cy(a)]
        if not above or not below:
            continue
        top, bottom = above[-1], below[0]
        band = [w for w in words if top <= _cy(w) <= bottom]
        keys = [_header_key(w["text"]) for w in band]
        if "PRODUCT" in keys and any(k in KNOWN_BRANDS for k in keys):
            # A taller merged header cell ("COMMON / PRICE") can print above the anchor's row.
            reach = top - 1.5 * (bottom - top)
            band += [w for w in words if reach <= _cy(w) < top and w["text"] in ("COMMON", "OVERALL")]
            return band, bottom
    return None


def _columns(page, header: list[dict], words: list[dict] | None = None, prev: "_Columns | None" = None) -> _Columns:
    keyed: list[tuple[float, str]] = []
    unknown: list[dict] = []
    family = "lgu"
    if any(w["text"] == "AREA" for w in header):
        # Layout family "area" (2022 to Feb 2024): an AREA header over "Province" and
        # "Cities" sub-columns, which print on a row of their own below the header.
        family = "area"
        top = min(w["top"] for w in header)
        words = words if words is not None else page.extract_words()
        for sub, key in (("Province", "PROVINCE"), ("Cities", "LGU")):
            found = sorted((w for w in words if w["text"] == sub and w["top"] > top), key=lambda w: w["top"])
            if found:
                keyed.append((_cx(found[0]), key))
            elif prev is not None and key in prev.names:  # continuation pages may skip the sub-header
                keyed.append(((prev.left(key) + prev.right(key)) / 2, key))
            else:
                raise LayoutError(f"page {page.page_number}: AREA header without a {sub!r} sub-column")
        header = [w for w in header if w["text"] != "AREA"]
    for w in header:
        key = _header_key(w["text"])
        if key:
            keyed.append((_cx(w), key))
        else:
            unknown.append(w)
    keyed.sort()
    # "COMMON PRICE" sometimes comes out letter-scrambled ("C P O R M I M CE O N").
    if "COMMON" not in [k for _, k in keyed] and keyed:
        tail = [w for w in unknown if _cx(w) > keyed[-1][0] and w["text"] not in ("RANGE", "V", *HELPER_COLUMNS)]
        letters = "".join(sorted("".join(w["text"] for w in tail)))
        for target in ("COMMONPRICE", "COMMON"):
            if letters and letters == "".join(sorted(target)):
                keyed.append((sum(_cx(w) for w in tail) / len(tail), "COMMON"))
                break
    keyed.sort()
    names = [k for _, k in keyed]
    if len(set(names)) != len(names):
        raise LayoutError(f"page {page.page_number}: repeated header columns {names}")
    for required in ("PROVINCE", "LGU", "PRODUCT"):
        if required not in names:
            raise LayoutError(f"page {page.page_number}: header has no {required} column ({names})")
    centers = [c for c, _ in keyed]
    vedges = _v_edges(page)
    xs = _cluster([e["x0"] for e in vedges])
    length = {x: sum(e["bottom"] - e["top"] for e in vedges if abs(e["x0"] - x) <= 2.0) for x in xs}
    if not xs:
        raise LayoutError(f"page {page.page_number}: no vertical cell borders")

    bounds = []
    left = [x for x in xs if x < centers[0]]
    if not left:
        raise LayoutError(f"page {page.page_number}: no border left of {names[0]}")
    bounds.append(left[-1])
    for i in range(len(names) - 1):
        cand = [x for x in xs if centers[i] < x < centers[i + 1]]
        if not cand:
            raise LayoutError(f"page {page.page_number}: no border between {names[i]} and {names[i + 1]}")
        if names[i] == "OVERALL":  # OVERALL may be split into min | - | max sub-cells
            bounds.append(cand[-1])
        elif names[i + 1] == "OVERALL":
            bounds.append(cand[0])
        elif len(cand) == 1:
            bounds.append(cand[0])
        else:
            # Extra rules inside a column are short (merged-cell pieces); the column rule runs the table's height.
            ranked = sorted(cand, key=lambda x: -length[x])
            if length[ranked[1]] > 0.5 * length[ranked[0]]:
                raise LayoutError(f"page {page.page_number}: several borders between {names[i]} and {names[i + 1]}")
            bounds.append(ranked[0])
    right = [x for x in xs if x > centers[-1]]
    if not right:
        raise LayoutError(f"page {page.page_number}: no border right of {names[-1]}")
    bounds.append(right[0])
    return _Columns(names, bounds, family)


# ---------------------------------------------------------------- pages

@dataclass
class _Row:
    product: str
    page: int  # index into pages
    cy: float
    top: float  # sheet coordinates (see _Doc)
    bottom: float


@dataclass
class _Page:
    number: int
    cols: _Columns
    top: float  # y of the table's first row top (header bottom border)
    bottom: float  # y of the last row's bottom
    rows: list[tuple[str, float]]  # (product, center y)
    words: dict[str, list[dict]]  # column -> words in the table body
    notes: list[str] = field(default_factory=list)

    @property
    def pitch(self) -> float:
        cys = [cy for _, cy in self.rows]
        return statistics.median(b - a for a, b in zip(cys, cys[1:])) if len(cys) > 1 else 8.0


def _drop_strays(page, stray: set[tuple]):
    """Remove one copy of each stray character (a real label may sit underneath it)."""
    if not stray:
        return page
    seen: dict[tuple, dict] = {}
    for c in page.chars:
        k = _char_key(c)
        if k in stray and k not in seen:
            seen[k] = c
    drop = {id(c) for c in seen.values()}
    return page.filter(lambda o: id(o) not in drop)


def _read_page(page, stray: set[tuple], prev: _Columns | None = None) -> _Page:
    page = _drop_strays(page, stray)
    words = page.extract_words()
    found = _find_header(page, words)
    if found is not None:
        header, header_bottom = found
        cols = _columns(page, header, words, prev)
    elif prev is not None and _borders_match(page, prev):
        cols, header_bottom = prev, 0.0  # a continuation page printed without the header row
    else:
        raise LayoutError(f"page {page.page_number}: header row not found")
    boxes = _banner_boxes(words, header_bottom)
    if boxes:
        page = page.filter(lambda o: o.get("object_type") != "char" or not any(
            b["x0"] - 0.5 <= _cx(o) <= b["x1"] + 0.5 and b["top"] - 0.5 <= _cy(o) <= b["bottom"] + 0.5 for b in boxes))

    by_col = _words_by_column(page, cols, header_bottom)

    # Product rows run until the first line that isn't a product (the footer, if any).
    rows: list[tuple[str, float]] = []
    footer = page.height
    for line in _lines(by_col["PRODUCT"]):
        p = _product(_text(line))
        if p is None:
            p = _reclaim_label_overflow(line, by_col["LGU"])
        if p is None:
            if not rows:
                raise LayoutError(f"page {page.page_number}: unexpected text {_text(line)!r} above the first product")
            footer = min(w["top"] for w in line)
            break
        rows.append((p, _line_cy(line)))
    pg = _Page(page.page_number, cols, header_bottom, header_bottom, rows, by_col)
    if rows:
        # The first row starts at the last border above its center and the last row ends
        # at the first border below its center (or half a row away, if no border is drawn).
        span = cols.right("PRODUCT") - cols.left("PRODUCT") - 1
        hy = [e["top"] for e in _h_edges(page) if e["x1"] - e["x0"] >= span]
        first, last = rows[0][1], rows[-1][1]
        pg.top = max((y for y in hy if first - pg.pitch <= y < first), default=first - pg.pitch / 2)
        pg.bottom = min((y for y in hy if last < y <= last + pg.pitch), default=last + pg.pitch / 2)
    start = pg.top - 0.25 * pg.pitch  # header text can spill below the header border ("RANGE")
    end = min(footer, pg.bottom + 0.5 * pg.pitch)
    extra = _check_nothing_outside(page, cols, header if found is not None else [], start, end)
    if extra:
        pg.notes.append(extra)
    for name in cols.names:
        by_col[name] = [w for w in by_col[name] if start < _cy(w) < end]
    # The tail of an overflowing product name ("DIESEL PLU|S") lands at the left edge of the next column.
    # It may stand alone ("S") or stick to the value ("S55.2").
    nxt = cols.value_columns[0]
    kept = []
    for w in by_col[nxt]:
        m = re.match(r"^[A-Za-z]{1,3}(?=\d|$)", w["text"])
        if m and w["x0"] < cols.left(nxt) + 3:
            rest = w["text"][m.end():]
            if not rest:
                continue
            w = {**w, "text": rest}
        kept.append(w)
    by_col[nxt] = kept
    return pg


def _label_chars(page) -> list[dict]:
    """Characters in the label columns (province and city) below the header."""
    found = _find_header(page, page.extract_words())
    if found is None:
        return []
    header, bottom = found
    try:
        x1 = _columns(page, header).right("LGU")
    except LayoutError:
        return []  # e.g. a continuation page without the AREA sub-header; _read_page decides
    return [c for c in page.chars if _cy(c) > bottom and _cx(c) < x1]


# Rows inside the table that aren't data: "REGION VII", a repeated "Province Cities"
# sub-header, "Liquid Fuels Price Range" (layout family "area").
# Matched on letters only, since the words can come out split ("Liq -uid Fuels").
_BANNER = re.compile(r"^(ProvinceCities)?(LiquidFuelsPriceRange)?(REGION[IVX]+|NIR)?$")


def _banner_boxes(words: list[dict], below: float) -> list[dict]:
    """Words of banner lines below the header; their characters are removed before parsing."""
    out = []
    for line in _lines([w for w in words if _cy(w) > below]):
        t = re.sub(r"[^A-Za-z]", "", _text(line))
        if t and _BANNER.match(t):
            out.extend(line)
    return out


_NUMERIC = re.compile(r"[\d.,()\-]+")
_PRICE = re.compile(r"\d{2,3}\.\d{1,2}")


def _words_by_column(page, cols: _Columns, below: float) -> dict[str, list[dict]]:
    """Words below the header, per column.

    A word inside one column goes there. A number that crosses a border is split
    there only if the characters leave a gap at it ("59.9|57.21", two cells run
    together); otherwise it is one wide number sticking out of its cell and goes
    to the column holding its center. Any other word that crosses a border is
    text run together across cells ("CityRON") and is split at the border.
    """
    out: dict[str, list[dict]] = {n: [] for n in cols.names}
    for w in page.extract_words(return_chars=True):
        if _cy(w) <= below:
            continue
        chars = w.pop("chars")
        homes = [cols.of(_cx(c)) for c in chars]
        if len(set(homes)) == 1:
            if homes[0] is not None:
                out[homes[0]].append(w)
            continue
        if _NUMERIC.fullmatch(w["text"]):
            # Two cells' numbers run together ("59.9|57.21", "49.27|50.74") leave a gap at
            # the border or split into two whole prices; a wide number overflowing its
            # cell does neither ("67.5|7"). Split only then.
            text = [c["text"] for c in chars]
            cuts = [i for i in range(1, len(chars))
                    if homes[i] != homes[i - 1] and (
                        chars[i]["x0"] - chars[i - 1]["x1"] >= 1.0
                        or (_PRICE.fullmatch("".join(text[:i]).split("-")[-1].strip())
                            and _PRICE.fullmatch("".join(text[i:]).split("-")[0].strip())))]
            if not cuts:
                home = cols.of(_cx(w))
                if home is not None:
                    out[home].append(w)
                continue
            for a, b in zip([0] + cuts, cuts + [len(chars)]):
                part = chars[a:b]
                home = cols.of((part[0]["x0"] + part[-1]["x1"]) / 2)
                if home is not None:
                    out[home].append({**w, "text": "".join(c["text"] for c in part), "x0": part[0]["x0"], "x1": part[-1]["x1"]})
            continue
        run: list[dict] = []
        for c, home in zip(chars + [None], homes + [object()]):
            if run and (c is None or home != cols.of(_cx(run[0]))):
                piece = {**w, "text": "".join(x["text"] for x in run), "x0": run[0]["x0"], "x1": run[-1]["x1"]}
                if cols.of(_cx(run[0])) is not None:
                    out[cols.of(_cx(run[0]))].append(piece)
                run = []
            if c is not None:
                run.append(c)
    return out


HELPER_COLUMNS = {"row", "col", "rowcol"}  # spreadsheet helper columns DOE left in (May 2026)


def _check_nothing_outside(page, cols: _Columns, header: list[dict], top: float, bottom: float) -> str | None:
    """Fail if the table body has text outside the known columns.

    Two known extras are allowed and reported: helper columns headed "row col"
    (May 2026), and an unlabeled column of small whole numbers right of the table
    (June 2026; station counts, by the look of them).
    """
    right = cols.bounds[-1]
    words = page.extract_words()
    head_top = min((w["top"] for w in header), default=0.0) - 20
    helpers = [w for w in words if w["text"] in HELPER_COLUMNS and _cx(w) > right and head_top < _cy(w) < top]
    helper_left = min((w["x0"] for w in helpers), default=None)
    counts = []
    for w in words:
        if not top < _cy(w) < bottom:
            continue
        x = _cx(w)
        if cols.bounds[0] <= x < right:
            continue
        if helper_left is not None and x >= helper_left - 15:
            continue
        if x >= right and re.fullmatch(r"\d{1,2}(\.0+)?", w["text"]):
            counts.append(w["text"])
            continue
        raise LayoutError(f"page {page.page_number}: {w['text']!r} at x={x:.0f} is outside every known column")
    if counts:
        return f"page {page.page_number}: ignored an unlabeled column of {len(counts)} small whole numbers right of the table"
    return None


def _not_a_price_page(page) -> bool:
    """A page appended after the table (an LPG report in Aug 2023): no header row, no fuel product names."""
    words = page.extract_words()
    if _find_header(page, words) is not None:
        return False
    texts = {w["text"] for w in words}
    return not texts & {"RON", "DIESEL", "KEROSENE"}


def _borders_match(page, cols: _Columns) -> bool:
    """True if this page has a vertical border at each of the columns' bounds."""
    xs = _cluster([e["x0"] for e in _v_edges(page)])
    return bool(xs) and all(any(abs(x - b) <= 2.5 for x in xs) for b in cols.bounds)


def _stray_keys(pdf: pdfplumber.PDF) -> set[tuple]:
    """Label characters that every later page prints at the same spot (the stray "Aklan"/"Boracay").

    Real labels differ from page to page, so a character at identical coordinates
    on every page after the first is a reprint. With only two pages, compare to page 1.

    Two different labels can still share letters at the same spot ("Cebu City" on
    page 2, "Catarman" on page 3 share the "C"). Such letters run on into the rest
    of their label on every page, while a stray, even one overprinting a real label,
    stands free at both ends on at least one page. Runs that never do are kept.
    """
    pages = [_label_chars(p) for p in pdf.pages[1:]]
    if not pages:
        return set()
    if len(pages) == 1:
        pages.append(_label_chars(pdf.pages[0]))
    keys = set.intersection(*({_char_key(c) for c in chars} for chars in pages))
    if not keys:
        return set()
    glue = 0.5
    runs: list[list[dict]] = []
    for c in sorted((c for c in pages[0] if _char_key(c) in keys), key=lambda c: (round(c["top"], 1), c["x0"])):
        last = runs[-1][-1] if runs else None
        if last is not None and round(last["top"], 1) == round(c["top"], 1) and c["x0"] <= last["x1"] + glue:
            runs[-1].append(c)
        else:
            runs.append([c])

    def free(run: list[dict], chars: list[dict]) -> bool:
        x0, x1, top = run[0]["x0"], max(c["x1"] for c in run), run[0]["top"]
        return not any(_char_key(c) not in keys and abs(c["top"] - top) < glue
                       and (abs(c["x1"] - x0) < glue or abs(c["x0"] - x1) < glue) for c in chars)

    return {_char_key(c) for run in runs if any(free(run, chars) for chars in pages) for c in run}


def _monitoring_period(pdf: pdfplumber.PDF) -> str | None:
    text = pdf.pages[-1].extract_text() or ""
    m = re.search(r"Date of Monitoring:?\s*(.+)", text)
    return " ".join(m.group(1).split()) if m else None


def detect_layout(pdf: pdfplumber.PDF) -> str:
    page = pdf.pages[0]
    words = page.extract_words()
    if not words:
        raise LayoutError("no text layer (scanned image)")
    covered = sum((i["x1"] - i["x0"]) * (i["bottom"] - i["top"]) for i in page.images)
    if covered > 0.8 * page.width * page.height:
        raise LayoutError("scanned image with an OCR text layer; OCR digits are not trusted")
    found = _find_header(page, words)
    if found is None:
        sample = " ".join(w["text"] for w in words[:40])
        raise LayoutError(f"unknown layout; first words: {sample[:200]!r}")
    return _columns(page, found[0]).signature()


# ---------------------------------------------------------------- sheet coordinates

class _Doc:
    """All pages stacked into one continuous 'sheet' coordinate, as Excel laid them out.

    s = offset(page) + (y - page.top). Page breaks fall between rows, so a merged
    cell that crosses a break keeps its true center in sheet coordinates.
    """

    def __init__(self, pages: list[_Page]):
        self.pages = pages
        self.offsets = []
        off = 0.0
        for pg in pages:
            self.offsets.append(off)
            off += pg.bottom - pg.top
        self.rows: list[_Row] = []
        for pi, pg in enumerate(pages):
            cys = [cy for _, cy in pg.rows]
            bounds = [pg.top] + [(a + b) / 2 for a, b in zip(cys, cys[1:])] + [pg.bottom]
            for k, (product, cy) in enumerate(pg.rows):
                self.rows.append(_Row(product, pi, cy, self.s(pi, bounds[k]), self.s(pi, bounds[k + 1])))

    def s(self, page_index: int, y: float) -> float:
        return self.offsets[page_index] + (y - self.pages[page_index].top)

    def blocks(self) -> list[list[int]]:
        """Row indexes per city/municipality block: products appear in order, a block restarts when they don't."""
        out: list[list[int]] = []
        prev = None
        for i, r in enumerate(self.rows):
            k = PRODUCTS.index(r.product)
            if prev is None or k <= prev:
                out.append([])
            out[-1].append(i)
            prev = k
        return out

    def labels(self, column: str) -> list[tuple[float, str, int, float]]:
        """(sheet center, text, page number, row height) per label; lines a row apart or less join."""
        out = []
        for pi, pg in enumerate(self.pages):
            if not pg.rows:
                continue
            items = sorted((_line_cy(ln), _text(ln)) for ln in _lines(pg.words[column]))
            merged: list[list] = []
            for cy, t in items:
                if merged and cy - merged[-1][2] < 1.6 * pg.pitch:
                    merged[-1][1] += " " + t
                    merged[-1][2] = cy
                    merged[-1][3].append(cy)
                else:
                    merged.append([cy, t, cy, [cy]])
            out += [(self.s(pi, sum(ys) / len(ys)), t, pg.number, pg.pitch) for _, t, _, ys in merged]
        return sorted(out)


def _merge_repeated_tails(doc: _Doc, blocks: list[list[int]], notes: list[str]) -> list[list[int]]:
    """Fold a short, unlabeled run that repeats the previous block's last products back into it.

    San Remigio, Oct 3 2023: RON 100 ... KEROSENE, DIESEL PLUS, KEROSENE in one 9-row merged cell.
    """
    lgu_s = [s for s, _, _, _ in doc.labels("LGU")]
    out: list[list[int]] = []
    for b in blocks:
        prods = [doc.rows[i].product for i in b]
        top, bottom = doc.rows[b[0]].top, doc.rows[b[-1]].bottom
        labeled = any(top <= s < bottom for s in lgu_s)
        if out and not labeled and len(b) < N:
            prev = [doc.rows[i].product for i in out[-1]]
            if prods == prev[len(prev) - len(prods):]:
                notes.append(f"rows {b[0]}-{b[-1]} repeat {prods} of the block above; folded into it")
                out[-1] = out[-1] + b
                continue
        out.append(b)
    return out


def _assign_lgus(doc: _Doc, blocks: list[list[int]], notes: list[str]) -> list[str]:
    found: dict[int, list[tuple[float, str]]] = {}
    extents = [(doc.rows[b[0]].top, doc.rows[b[-1]].bottom) for b in blocks]
    for s, text, page, pitch in doc.labels("LGU"):
        hit = [i for i, (t, b) in enumerate(extents) if t <= s < b]
        if not hit:
            raise LayoutError(f"page {page}: city label {text!r} lies outside every block")
        b = hit[0]
        # Centered on the whole block, or on the block's part on one page if it crosses a break.
        mids = [sum(extents[b]) / 2]
        pages_of = sorted({doc.rows[i].page for i in blocks[b]})
        if len(pages_of) > 1:
            for pi in pages_of:
                part = [doc.rows[i] for i in blocks[b] if doc.rows[i].page == pi]
                mids.append((part[0].top + part[-1].bottom) / 2)
        found.setdefault(b, []).append((min(abs(s - m) for m in mids) / pitch, text))
    labels = []
    for b in range(len(blocks)):
        cands = sorted(found.get(b, []))
        if not cands:
            raise LayoutError(f"block {b} (row {blocks[b][0]}): no city/municipality label")
        off, best = cands[0]
        if off > 1.0:
            raise LayoutError(f"block {b}: label {best!r} is {off:.1f} rows off its block's center")
        if len(cands) > 1:
            # A label reprinted after a page break is the same name. Two different names
            # mean two places' rows ran together (a block missing its first products right
            # after one missing its last), and the prices can't be split between them.
            others = {normalize(t) for _, t in cands[1:]} - {normalize(best)}
            if others:
                raise LayoutError(f"block {b}: labels {[t for _, t in cands]} share one block of rows")
            notes.append(f"block {b}: kept {best!r}, ignored {[t for _, t in cands[1:]]}")
        labels.append(best)
    return labels


def _assign_provinces(doc: _Doc, blocks: list[list[int]]) -> list[tuple[str, int, int]]:
    """[(province, first_block, end_block)] solved from label positions.

    Two printing modes are seen. Either a label is printed once, centered on the
    whole span in sheet coordinates, or a span that crosses page breaks gets its
    label reprinted on every page, centered on that page's part. Consecutive
    labels with the same text on consecutive pages are one span. A span's end
    follows from its start and its last label, and must land on a block edge.
    """
    edges = [doc.rows[b[0]].top for b in blocks] + [doc.rows[blocks[-1][-1]].bottom]
    page_index = {pg.number: i for i, pg in enumerate(doc.pages)}
    groups: list[tuple[str, list[tuple[float, int, float]]]] = []
    for s, text, page, pitch in doc.labels("PROVINCE"):
        pi = page_index[page]
        if groups and groups[-1][0] == text and pi == groups[-1][1][-1][1] + 1:
            groups[-1][1].append((s, pi, pitch))
        else:
            groups.append((text, [(s, pi, pitch)]))
    spans = []
    start = 0
    for text, labels in groups:
        s, pi, pitch = labels[-1]
        if len(labels) == 1:
            end = 2 * s - edges[start]
        else:  # the last label centers the span's part on its own page
            end = 2 * s - doc.offsets[pi]
        j = min(range(len(edges)), key=lambda j: abs(edges[j] - end))
        if abs(edges[j] - end) > 0.6 * pitch or j <= start:
            raise LayoutError(f"page {doc.pages[pi].number}: province {text!r} doesn't center a span starting at block {start}")
        spans.append((text, start, j))
        start = j
    if start != len(blocks):
        raise LayoutError(f"province spans cover {start} of {len(blocks)} blocks")
    return spans


def _cebu_span_local(doc: _Doc, blocks: list[list[int]], lgus: list[str]) -> list[tuple[str, int, int]]:
    """Fallback when the whole-document solve fails: find the Cebu span on its own.

    The span is the run of consecutive blocks whose labels are Cebu places around
    the "Cebu" label. It counts if every "Cebu" label is centered on the run (or on
    the run's part of the label's page), or top-aligned on it, or else if neither
    end block could belong to another province: its name is unique to Cebu in the
    Visayas (seeds/visayas_lgus.csv), or the province that shares the name has no
    label on or just beyond it (Talisay City next to Biliran is Cebu's; next to a
    "Negros Occidental" label it wouldn't be).
    """
    all_labels = doc.labels("PROVINCE")
    labels = [(s, page, pitch) for s, text, page, pitch in all_labels if text.replace(" ", "").lower() == TARGET_PROVINCE]
    if not labels:
        return []
    extents = [(doc.rows[b[0]].top, doc.rows[b[-1]].bottom) for b in blocks]
    is_cebu = [match_cebu_lgu(label) is not None for label in lgus]
    s0 = labels[0][0]
    k = next((i for i, (t, b) in enumerate(extents) if t <= s0 < b), None)
    if k is None or not is_cebu[k]:
        raise LayoutError("the Cebu label doesn't sit on a Cebu city/municipality")
    i, j = k, k + 1
    while i > 0 and is_cebu[i - 1]:
        i -= 1
    while j < len(blocks) and is_cebu[j]:
        j += 1
    page_index = {pg.number: n for n, pg in enumerate(doc.pages)}
    centered = True
    for s, page, pitch in labels:
        if not extents[i][0] <= s < extents[j - 1][1]:
            raise LayoutError(f"page {page}: a Cebu label lies outside the run of Cebu places (blocks {i}-{j - 1})")
        mids = [(extents[i][0] + extents[j - 1][1]) / 2]
        pi = page_index[page]
        part = [doc.rows[r] for b in blocks[i:j] for r in b if doc.rows[r].page == pi]
        if part:
            mids.append((part[0].top + part[-1].bottom) / 2)
        centered &= min(abs(s - m) for m in mids) <= 0.6 * pitch
    # Top-aligned labels (layout "area"): the first Cebu label sits in the run's first
    # block, and the next province's label sits in the first block after the run.
    def first_label_block(lo: float, hi: float) -> bool:
        return any(lo <= s < hi and text.replace(" ", "").lower() != TARGET_PROVINCE for s, text, _, _ in all_labels)

    top_aligned = extents[i][0] <= labels[0][0] < extents[i][1] and (
        j == len(blocks) or first_label_block(*extents[j]))
    def norm(name: str) -> str:
        return name.replace(" ", "").lower()

    def end_is_cebu(k: int, outward: int) -> bool:
        """A run end whose name another province shares belongs to Cebu only if that
        province's span can't reach it: none of its labels on the block, and the nearest
        province label beyond the block belongs to someone else."""
        rivals = {norm(p) for p in other_provinces_with(lgus[k])}
        if not rivals:
            return True
        top, bottom = extents[k]
        if any(top <= s < bottom and norm(t) in rivals for s, t, _, _ in all_labels):
            return False
        beyond = [(s, t) for s, t, _, _ in all_labels if (s >= bottom if outward > 0 else s < top)]
        if not beyond:
            return True
        nearest = min(beyond, key=lambda st: abs(st[0] - (bottom if outward > 0 else top)))
        return norm(nearest[1]) not in rivals

    if not centered and not top_aligned and not (end_is_cebu(i, -1) and end_is_cebu(j - 1, +1)):
        raise LayoutError(f"the Cebu label isn't centered on the run of Cebu places (blocks {i}-{j - 1}), "
                          f"and an end ({lgus[i]!r} or {lgus[j - 1]!r}) could belong to a neighbouring province")
    return [("Cebu", i, j)]


def _same_columns(a: _Columns, b: _Columns) -> bool:
    norm = lambda c: [("JETTI" if n == "PTT" else n) for n in c.names if n != "COMMON"]
    return norm(a) == norm(b)


def parse_pdf(path: str | Path) -> ParseResult:
    with pdfplumber.open(path) as pdf:
        layout = detect_layout(pdf)
        result = ParseResult(layout_version=layout, monitoring_period=_monitoring_period(pdf))
        stray = _stray_keys(pdf)
        pages: list[_Page] = []
        for i, page in enumerate(pdf.pages):
            if pages and _not_a_price_page(page):
                result.notes.append(f"pages {page.page_number}-{len(pdf.pages)} ignored: no header row and no fuel products")
                break
            pages.append(_read_page(page, stray if i else set(), pages[0].cols if pages else None))
    for pg in pages:
        result.notes.extend(pg.notes)
    for pg in pages[1:]:
        if not _same_columns(pg.cols, pages[0].cols):
            raise LayoutError(f"page {pg.number}: columns {pg.cols.names} differ from page 1 ({pages[0].cols.names})")

    doc = _Doc(pages)
    blocks = doc.blocks()
    if not blocks:
        raise LayoutError("no product rows")
    blocks = _merge_repeated_tails(doc, blocks, result.notes)
    for b in blocks:
        got = {doc.rows[i].product for i in b}
        if len(got) != N:
            result.notes.append(f"block at row {b[0]} has {len(got)} products: missing {[p for p in PRODUCTS if p not in got]}")
    lgus = _assign_lgus(doc, blocks, result.notes)
    try:
        spans = _assign_provinces(doc, blocks)
    except LayoutError as exc:
        try:
            spans = _cebu_span_local(doc, blocks, lgus)
        except LayoutError as local:
            raise LayoutError(f"{exc} (Cebu-only fallback: {local})") from None
        result.notes.append(f"provinces solved for Cebu only ({exc})")
    for name, _, _ in spans:
        if not result.provinces or result.provinces[-1] != name:
            result.provinces.append(name)

    # Values: each word goes to the nearest product row on its page.
    row_index = {(r.page, r.cy): i for i, r in enumerate(doc.rows)}
    cells: dict[tuple[int, str], list[tuple[int, str]]] = {}  # (row, column) -> [(page, text)]
    names0 = set(pages[0].cols.names)
    for pi, pg in enumerate(pages):
        tol = 0.45 * pg.pitch
        for column in pg.cols.value_columns:
            for w in sorted(pg.words[column], key=lambda w: w["x0"]):
                if not pg.rows:
                    raise LayoutError(f"page {pg.number}: value {w['text']!r} on a page without rows")
                _, cy = min(pg.rows, key=lambda r: abs(r[1] - _cy(w)))
                if abs(cy - _cy(w)) > tol:
                    raise LayoutError(f"page {pg.number}: value {w['text']!r} at y={_cy(w):.1f} sits between rows")
                # Pages of one file may disagree on PTT/JETTI; use page 1's name for the column.
                name = column if column in names0 else ("JETTI" if column == "PTT" else "PTT")
                cells.setdefault((row_index[(pi, cy)], name), []).append((pg.number, w["text"]))

    columns = pages[0].cols.value_columns
    for province, b0, b1 in spans:
        if province.replace(" ", "").lower() != TARGET_PROVINCE:
            continue
        for b in range(b0, b1):
            match = match_cebu_lgu(lgus[b])
            if match is None:
                raise LayoutError(f"{lgus[b]!r} is listed under Cebu but is not in the Cebu seed")
            psgc, area = match
            first_row: dict[str, int] = {}
            for row in blocks[b]:
                product = doc.rows[row].product
                if product in first_row:  # a repeated row (see _merge_repeated_tails)
                    for column in columns:
                        a, d = cells.get((first_row[product], column)), cells.get((row, column))
                        if [t for _, t in a or []] != [t for _, t in d or []]:
                            raise LayoutError(f"{lgus[b]!r}: repeated {product} row disagrees in {column}")
                    continue
                first_row[product] = row
                for column in columns:
                    got = cells.get((row, column))
                    if not got:
                        continue
                    raw = " ".join(t for _, t in got)
                    if _is_empty(raw):
                        continue
                    lo, hi = parse_cell(raw)
                    if column == "OVERALL" and hi is None:
                        hi = lo  # DOE leaves the max blank when every price in the row is the same
                    result.cells.append(PriceCell(got[0][0], province, lgus[b], area, psgc, product, column, raw, lo, hi))
    return result
