# Cebu Fuel Prices

Weekly pump prices across Cebu, by city/municipality, product and brand, parsed from the Department of Energy's (DOE) Visayas price-monitoring PDFs into a tested DuckDB warehouse and a static dashboard.

**Live dashboard: https://zenthiccc.github.io/Cebu-Fuel-Prices/** (rebuilt every Friday)

**One result:** Cebu City's diesel common price went from **₱55.95/L in the week of Feb 24, 2026 to ₱149.50/L in the week of Apr 7, 2026**: up ₱93.55 (+167%) in six weeks, then back under ₱80 by mid-May. Both figures are from DOE's own PDFs and were checked by hand against them.

[![A tour of the dashboard: this week, price history, brand spread, fill-up cost and data quality](docs/screenshots/tour.gif)](https://zenthiccc.github.io/Cebu-Fuel-Prices/)

## Ask an AI assistant (MCP server)

[`mcp-server/`](./mcp-server) is a [Model Context Protocol](https://modelcontextprotocol.io) server over the same marts. It lets Claude, ChatGPT/Codex, Cursor, Gemini or VS Code answer "where is diesel cheapest this week?" from tested data, with the DOE report cited:

```sh
claude mcp add cebu-fuel -- docker run -i --rm ghcr.io/zenthiccc/cebu-fuel-mcp --transport stdio
```

It has eight read-only tools (latest prices, history, brand comparison, area ranking, fill-up cost, weekly changes, coverage), stdio and Streamable HTTP transports, and a Docker image. The weekly run publishes the marts for it and runs its tests against them. Details in [mcp-server/README.md](./mcp-server/README.md).

## Architecture

```mermaid
flowchart LR
    subgraph SRC["Source: DOE website"]
        idx["Index page<br/>431 report links, 2018–"]
        pdf["Weekly PDFs"]
    end

    subgraph EXTRACT["E · Extract (ingest/, Python)"]
        scrape["scrape_index.py<br/>find report links"]
        download["download.py<br/>1 req/s, each file once"]
        parse["parse_pdf.py<br/>pdfplumber, by position<br/>keeps Cebu cells only"]
    end

    subgraph LAKE["Data lake: plain files"]
        man[("manifest.csv<br/>one row per file · in git")]
        raw[("data/raw/*.pdf<br/>original PDFs · not in git")]
        cells[("data/parsed/&lt;sha256&gt;.csv<br/>price cells as text + numbers · in git")]
    end

    subgraph WH["Data warehouse: data/warehouse.duckdb"]
        rawdb[("raw schema<br/>files, price_cells")]
        seeds[("seeds<br/>LGUs, aliases, brands, products")]
        stg["staging (views)<br/>stg_files, stg_price_cells, stg_areas"]
        int["intermediate (views)<br/>int_price_cells_valid"]
        marts[("marts (tables)<br/>fct_weekly_price, fct_weekly_common_price,<br/>fct_week_over_week, fct_brand_spread,<br/>dim_*, dq_cell_issues")]
    end

    subgraph SERVE["Serving: dashboard/"]
        dashdb[("data/dashboard.duckdb<br/>copy of the marts, DuckDB 1.x format")]
        evidence["Evidence.dev static site<br/>→ GitHub Pages"]
        mcp["mcp-server/<br/>MCP tools for AI assistants"]
    end

    idx --> scrape -->|new links| man
    man -->|URLs not yet downloaded| download
    pdf --> download --> raw --> parse --> cells
    parse -->|parse_status| man
    man & cells -->|"L · Load: load.py"| rawdb
    rawdb -->|"T · Transform: dbt build"| stg
    seeds --> stg
    stg --> int --> marts
    seeds --> marts
    marts -->|"export (ingest.cli export)"| dashdb --> evidence
    dashdb -->|"published on Pages"| mcp
```

It's ELT, not ETL: Python only gets the numbers out of the PDFs and lands them as files. All cleaning, joining and testing happens inside the warehouse with dbt.

| Part | What it does | Where it lives |
|---|---|---|
| **E · Extract** | Scrape the index, download new PDFs, parse each PDF into price cells (Cebu only, raw text kept) | `ingest/scrape_index.py`, `download.py`, `parse_pdf.py` |
| **Data lake** | Untransformed files: the original PDFs, the parsed cells, and the manifest of every file seen | `data/raw/` (not in git), `data/parsed/`, `manifest.csv` |
| **L · Load** | Replace the `raw` schema with the manifest and the parsed cells, as is | `ingest/load.py` → `raw.files`, `raw.price_cells` |
| **Data warehouse** | DuckDB file with the layers `raw` → `staging` → `intermediate` → `marts`, plus `seeds` | `data/warehouse.duckdb` (not in git) |
| **T · Transform** | dbt models: canonical names and PSGC codes, typed week dates, out-of-range prices flagged and kept out of the marts, facts and dimensions, 51 tests | `dbt/models/`, `dbt/seeds/`, `dbt/tests/` |
| **Serving** | The marts copied to a file Evidence's older DuckDB can read, then SQL + Markdown pages built into a static site. The same file is published on Pages for the MCP server | `data/dashboard.duckdb`, `dashboard/`, `mcp-server/` |

"Data lake" here means a folder of files, not cloud object storage. It plays the same part: the untouched source files kept beside the data parsed from them, so the warehouse can be rebuilt from them at any time.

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
mcp-server/  MCP server over the marts (its own package, tests, Dockerfile and release workflow)
tests/       pytest; fixtures/ = 6 sample PDFs + expected CSVs
data/        raw/ (PDFs, not in git), parsed/ (in git), *.duckdb (not in git)
manifest.csv one row per downloaded report, with parse status and reason
```

Source: [DOE Visayas pump prices](https://doe.gov.ph/data-and-prices/liquid-fuels/retail-pump-prices/visayas-pump-prices). Place codes from the PSA's PSGC, via the [PSGC API mirror](https://psgc.gitlab.io/api/).
