# Cebu Fuel Prices

Weekly pump prices across Cebu, by city/municipality, product and brand, parsed from the Department of Energy's (DOE) Visayas price-monitoring PDFs into a tested DuckDB warehouse and a static dashboard.

**Live dashboard: https://zenthiccc.github.io/Cebu-Fuel-Prices/** (rebuilt every Friday)

**One result:** Cebu City's diesel common price went from **₱55.95/L in the week of Feb 24, 2026 to ₱149.50/L in the week of Apr 7, 2026**: up ₱93.55 (+167%) in six weeks, then back under ₱80 by mid-May. Both figures are from DOE's own PDFs and were checked by hand against them.

[![A tour of the dashboard: this week, price history, brand spread, fill-up cost and data quality](docs/screenshots/tour.gif)](https://zenthiccc.github.io/Cebu-Fuel-Prices/)

## Architecture

```mermaid
flowchart LR
    idx["DOE index page<br/>(431 report links, 2018–)"] -->|scrape_index.py| man[(manifest.csv<br/>one row per file)]
    idx -->|download.py<br/>1 req/s, once per file| raw["data/raw/*.pdf<br/>(not in git)"]
    raw -->|parse_pdf.py<br/>pdfplumber, by position| cells["data/parsed/&lt;sha256&gt;.csv<br/>Cebu cells, in git"]
    man --> load
    cells --> load["load.py"] --> wh[("DuckDB<br/>raw schema")]
    wh -->|dbt build<br/>seeds, models, 51 tests| marts[("staging → marts<br/>fct_weekly_price, fct_brand_spread, ...")]
    marts -->|export| dash["Evidence.dev<br/>static site"]
```

A scheduled GitHub Actions run (`.github/workflows/weekly.yml`, Fridays) does scrape → parse new → load → `dbt build` → commit new data → dashboard build → GitHub Pages. Any failing dbt test fails the run, and so does a new report that doesn't parse (after its data is committed and the dashboard deployed).

## Why DuckDB, not Spark

The whole dataset is about 47,000 Cebu price cells from 190 reports, growing by 130 to 250 cells a week. That fits in memory on any laptop many times over. DuckDB runs in-process, needs no cluster, reads CSV and Parquet directly, and dbt supports it through `dbt-duckdb`. Spark would add a JVM, a cluster model and minutes of startup to queries that finish in milliseconds. The hard part of this project is getting correct numbers out of PDFs, not data volume.

## What makes the PDFs hard

The reports are Excel sheets printed to PDF. They have a real text layer, but the table structure survives only as positions on the page. The parser (`ingest/parse_pdf.py`) works from geometry: cell borders, header-word positions and row centers. It fails loudly rather than guess. The main traps (full list in [PLAN.md](./PLAN.md#parsing-gotchas)):

1. **Labels sit mid-block.** City names are centered in merged cells, so they print on the 4th of 7 product rows, and province names in the middle of their span. Rows differ in height and spans cross page breaks, so the parser places labels in "sheet coordinates" (pages stacked as Excel laid them out). It handles both of Excel's print modes: the label printed once, centered on the whole span, or reprinted on each page.
2. **Stray labels.** "Aklan" and "Boracay" (and sometimes others) are reprinted at the same coordinates on every page, sometimes on top of a real name ("BBaonratacyaayn" = Bantayan + Boracay). Characters at identical coordinates on every later page are dropped.
3. **Text crosses cell borders.** Long names spill into the next column, two cells' numbers merge into one word ("49.2750.74"), and wide ranges stick out of their cell. Words are assigned per column with explicit rules for each case.
4. **Four formats over eight years.** Scans (2018–2022, never OCR'd here), an "AREA" layout (2023), and the current layout with PTT, later renamed JETTI. Each file records its `layout_version`, and each layout has a fixture test.
5. **Homonyms.** Talisay City, San Remigio, Santa Fe and others also exist in other Visayas provinces. When province spans can't be solved from the label positions, a Cebu place at the edge of the Cebu run is accepted only if the province sharing its name has no label next to it.

How do we know the output is right? Each fixture's expected CSV was cross-checked row by row against `pdftotext -layout`. Across the whole archive, every brand price is checked against DOE's own OVERALL range for its row: all 918 values outside it are whole pesos within ₱0.50 of the bound (Excel rounding a narrow cell), and none is far off.

## Data coverage

- **Oldest report on DOE's index:** the week of **April 3, 2018** (431 weekly reports, 2018-04-03 to 2026-11-24, as of 2026-11-28; the dashboard's [data-quality page](https://zenthiccc.github.io/Cebu-Fuel-Prices/data-quality/) has the current count).
- **Parsed:** 190 reports. Every week from February 21, 2023 on (one scanned week in November 2023 aside), plus four weeks in 2019–2021. Earlier reports are scanned images, and this project doesn't trust OCR'd digits, so they are recorded as failed with that reason in `manifest.csv` and on the dashboard's data-quality page.
- Prices are DOE's *prevailing* prices: what most of the stations it phoned were charging, not every station's price.

| | |
|---|---|
| ![Price history](docs/screenshots/history.jpg) | ![Brand spread](docs/screenshots/brands.jpg) |

## Running it

Needs `uv` (Python 3.13) and Node 18+.

```sh
uv sync
uv run python -m ingest.cli scrape     # list the index, download new reports (politely)
uv run python -m ingest.cli parse      # parse every report (or `parse --new`), status in manifest.csv
uv run python -m ingest.cli load       # manifest + parsed cells -> data/warehouse.duckdb
(cd dbt && uv run dbt build --profiles-dir .)
uv run python -m ingest.cli export     # marts -> data/dashboard.duckdb, readable by Evidence's DuckDB
(cd dashboard && npm ci && npm run sources && npm run dev)
uv run pytest
```

`uv run python -m ingest.cli fixtures` re-downloads the test PDFs from DOE and checks their sha256 against `tests/fixtures/sources.csv`.

## Layout

```
ingest/      scrape_index.py, download.py, parse_pdf.py, parse_all.py, load.py, lgus.py, cli.py
dbt/         models/{staging,intermediate,marts}, seeds (PSGC codes, aliases, products, brands), tests
dashboard/   Evidence.dev pages: this week, history, brand spread, fill-up cost, data quality
tests/       pytest; fixtures/ = 6 sample PDFs + expected CSVs
data/        raw/ (PDFs, not in git), parsed/ (in git), *.duckdb (not in git)
manifest.csv one row per downloaded report, with parse status and reason
```

Source: [DOE Visayas pump prices](https://doe.gov.ph/data-and-prices/liquid-fuels/retail-pump-prices/visayas-pump-prices). Place codes from the PSA's PSGC, via the [PSGC API mirror](https://psgc.gitlab.io/api/).
