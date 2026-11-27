"""Scrape the DOE Visayas pump-prices index page into a list of report entries.

The page is one table: a row per year, whose second cell holds nested lists of
month headings and links. Each link's text is the monitoring period, for example
"November 17 to 23", "October 27 to November 2" or (before 2021) "December 3".
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass

from selectolax.lexbor import LexborHTMLParser

INDEX_URL = "https://doe.gov.ph/data-and-prices/liquid-fuels/retail-pump-prices/visayas-pump-prices"

MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
# "Febuary" appears on the live page, so match months by their first three letters.
_MONTH = r"([A-Za-z]{3})[A-Za-z]*\.?"
_LABEL = re.compile(
    rf"^{_MONTH}\s+(\d{{1,2}})(?:,\s*(\d{{4}}))?"  # start: month day[, year]
    rf"(?:\s*(?:to|-)\s*(?:{_MONTH}\s+)?(\d{{1,2}})(?:,\s*(\d{{4}}))?)?"  # end: [month] day[, year]
    r"\s*(?:\((.*)\))?$"  # optional note, e.g. "(Province of Bohol)"
)


@dataclass(frozen=True)
class IndexEntry:
    year: int  # the year row the link sits in
    label: str  # link text, whitespace-normalized
    url: str
    week_start: dt.date
    week_end: dt.date | None  # None when the label is a single date
    note: str | None  # parenthesized note in the label, if any


class LabelError(ValueError):
    pass


def _month(token: str) -> int:
    try:
        return MONTHS[token[:3].lower()]
    except KeyError:
        raise LabelError(f"unknown month {token!r}") from None


def parse_label(label: str, row_year: int) -> tuple[dt.date, dt.date | None, str | None]:
    """Turn a link label into (week_start, week_end, note).

    Years written inside labels are unreliable ("January 30, 2023 to February 1, 2024"
    sits in the 2024 row), so the row year wins, except for a December-to-January
    week, where the start falls in the year before the end.
    """
    m = _LABEL.match(label)
    if not m:
        raise LabelError(f"unrecognized label {label!r}")
    sm, sd, sy, em, ed, ey, note = m.groups()
    start_month = _month(sm)
    if ed is None:
        return dt.date(row_year, start_month, int(sd)), None, note
    end_month = _month(em) if em else start_month
    if start_month == 12 and end_month == 1:
        # An explicit end year is the reliable anchor. Without one, the row may be the
        # start year ("December 26 to January 1, 2024" sits in the 2023 row) or the end
        # year ("December 31, 2024 to January 6, 2025" in the 2025 row). Weeks start on
        # a Tuesday, so take the reading whose start is one; else the row is the start year.
        if ey:
            end_year = int(ey)
        else:
            tuesdays = [y for y in (row_year, row_year - 1) if dt.date(y, 12, int(sd)).weekday() == 1]
            end_year = (tuesdays[0] if len(tuesdays) == 1 else row_year) + 1
        start_year = end_year - 1
    else:
        start_year = end_year = row_year
    start = dt.date(start_year, start_month, int(sd))
    end = dt.date(end_year, end_month, int(ed))
    if not dt.timedelta(0) <= end - start <= dt.timedelta(days=10):
        raise LabelError(f"implausible period {start}..{end} from {label!r}")
    return start, end, note


def parse_index(html: str) -> list[IndexEntry]:
    tree = LexborHTMLParser(html)
    article = tree.css_first("article.prose")
    if article is None:
        raise ValueError("index page has no article.prose; the page layout changed")
    entries: list[IndexEntry] = []
    for tr in article.css("tr"):
        tds = tr.css("td")
        if len(tds) < 2:
            continue
        year_text = tds[0].text(strip=True)
        if not re.fullmatch(r"\d{4}", year_text):
            raise ValueError(f"unexpected year cell {year_text!r}")
        year = int(year_text)
        for a in tds[1].css("a"):
            href = (a.attributes.get("href") or "").strip()
            if not href:
                continue
            label = " ".join(a.text().split())
            start, end, note = parse_label(label, year)
            entries.append(IndexEntry(year, label, href, start, end, note))
    if not entries:
        raise ValueError("index page lists no reports")
    return entries
