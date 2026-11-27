import datetime as dt

import pytest

from ingest.scrape_index import LabelError, parse_index, parse_label

D = dt.date


@pytest.mark.parametrize("label,year,expected", [
    ("November 17 to 23", 2026, (D(2026, 11, 17), D(2026, 11, 23), None)),
    ("October 27 to November 2", 2026, (D(2026, 10, 27), D(2026, 11, 2), None)),
    ("September 29 to Oct 5", 2026, (D(2026, 9, 29), D(2026, 10, 5), None)),
    ("Febuary 24 to March 2", 2026, (D(2026, 2, 24), D(2026, 3, 2), None)),
    ("December 30, 2025 to January 5, 2026", 2026, (D(2025, 12, 30), D(2026, 1, 5), None)),
    ("December 26 to January 1, 2024", 2023, (D(2023, 12, 26), D(2024, 1, 1), None)),
    # No year written: weeks start on a Tuesday, which settles whether the row is the
    # start year or the end year (DOE has used both).
    ("December 29 to January 4", 2026, (D(2026, 12, 29), D(2027, 1, 4), None)),
    ("December 29 to January 4", 2027, (D(2026, 12, 29), D(2027, 1, 4), None)),
    ("December 26 to January 1", 2023, (D(2023, 12, 26), D(2024, 1, 1), None)),
    ("December 26 to January 1", 2024, (D(2023, 12, 26), D(2024, 1, 1), None)),
    # The written year is a typo; the row year wins.
    ("January 30, 2023 to February 1, 2024", 2024, (D(2024, 1, 30), D(2024, 2, 1), None)),
    ("October 13 to 16 (Province of Bohol)", 2025, (D(2025, 10, 13), D(2025, 10, 16), "Province of Bohol")),
    ("December 3", 2019, (D(2019, 12, 3), None, None)),
])
def test_parse_label(label, year, expected):
    assert parse_label(label, year) == expected


@pytest.mark.parametrize("label", ["Latest report", "November 17 to 3"])
def test_parse_label_rejects(label):
    with pytest.raises(LabelError):
        parse_label(label, 2026)


def test_parse_index_minimal_page():
    html = """<article class="prose"><table><tbody>
      <tr><td><p><strong>2026</strong></p></td><td><ul><li>November</li><li><ul>
        <li><a href="https://example.test/a.pdf">November 10 to 16</a></li>
        <li><a href="https://example.test/b.pdf">November 17 to 23</a></li>
      </ul></li></ul></td></tr>
      <tr><td><p>2018</p></td><td><ul><li><a href=" https://example.test/c ">April  3</a></li></ul></td></tr>
    </tbody></table></article>"""
    entries = parse_index(html)
    assert [(e.url, e.week_start, e.week_end) for e in entries] == [
        ("https://example.test/a.pdf", D(2026, 11, 10), D(2026, 11, 16)),
        ("https://example.test/b.pdf", D(2026, 11, 17), D(2026, 11, 23)),
        ("https://example.test/c", D(2018, 4, 3), None),
    ]
