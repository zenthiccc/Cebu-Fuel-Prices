# Plan: Cebu Fuel Prices

A weekly ELT pipeline that turns the Department of Energy's (DOE) Visayas pump-price PDFs into a tested DuckDB warehouse and a public dashboard of fuel prices across Cebu.

- **Scope now:** DOE fuel prices, Cebu province only.
- **Later, after milestone 5:** other Visayas provinces, BSP exchange rates, Brent crude for a price estimate. Other sources (DA food prices, PSA inflation) are on hold; see the notes on sources at the end.
- **Why:** a portfolio piece that shows real data engineering: messy PDFs, a warehouse modeled with dbt and checked with data tests, scheduled runs, and a dashboard.

Written 2026-11-27. Every fact under "Source" was checked that day against a live report, the one for the week of November 17–23, 2026, and then against the full archive (430 reports) during milestones 1–3 the same night.

## Source: DOE Visayas weekly pump prices

- **Index page:** `https://doe.gov.ph/data-and-prices/liquid-fuels/retail-pump-prices/visayas-pump-prices`. One PDF per week, newest first.
  - The old `doe.gov.ph/retail-pump-prices-visayas` URL returns a "Page Not Found" page, and `legacy.doe.gov.ph` no longer resolves.
- **File links:** spread across two hosts with inconsistent names (mixed case, spaces, `-1` suffixes), for example:
  - `https://prod-cms.doe.gov.ph/documents/d/guest/vfo-price-monitoring-081826_with-lgu-and-field-pdf`
  - `https://d24qbtp4vooyzi.cloudfront.net/api/media/file/NEW%20VFO%20PRICE%20MONITORING%20111726_%20with%20LGU%20AND%20DOE%20Field.pdf?prefix=dev%2Fmedia`

  Discover links by scraping the index; don't build URLs from a pattern.
- **Index structure:** one `<table>` inside `article.prose`, a row per year. The link text is the monitoring period: "November 17 to 23", "October 27 to November 2", "September 29 to Oct 5", a single date before 2021 ("December 3"). Quirks the scraper handles (`ingest/scrape_index.py`, tested): "Febuary"; written years that are wrong ("January 30, 2023 to February 1, 2024" in the 2024 row), so the row year wins except for December-to-January weeks, which DOE files under either year's row: a written end year decides, else the reading whose start is a Tuesday (411 of 431 weeks start on one); periods of up to 10 days; two Bohol-only reports labeled "(Province of Bohol)" (Oct 2025, after the earthquake).
- **Archive (checked 2026-11-27):** 430 reports, **2018-04-03 to 2026-11-17**, no duplicate files. About 356 MB in total; the old scans are larger than the recent ~360 KB exports.
- **Format:** a PDF exported from Excel (producer: Quartz PDFContext, creator: Excel), with a real text layer, so `pdftotext -layout` works and no OCR is needed. Sample file: `tests/fixtures/doe_visayas_2026-11-17.pdf`, 4 pages.
  - Title: "REGIONS 6-8 & NIR (For the week: Tuesday - Monday)".
  - ~~The report date isn't in the PDF text.~~ Corrected: the last page ends with "Date of Monitoring: November 17-23, 2026" (older layouts print it at the top). The parser records it as `monitoring_period`; the week itself still comes from the index entry.
- **Formats over time** (from parsing the whole archive):
  | Period | Format | Parsed? |
  |---|---|---|
  | 2018-04 to 2022-12 | scanned images; a few have an OCR text layer | no: failed with a reason (we never trust OCR digits) |
  | 2019-09, 2020-07, 2021-03, 2021-08 (4 files) and 2023-02-21 to 2024-02 | text PDF, layout **area**: `AREA (Province, Cities) | PRODUCT | brands | OVERALL RANGE | COMMON`, `-` in empty cells | yes |
  | 2024-03 to 2026-03 | text PDF, layout **lgu** with `PTT` | yes |
  | 2026-03 to now | text PDF, layout **lgu** with `JETTI` (PTT renamed) | yes |
  `layout_version` in the manifest is the family plus its exact column set, e.g. `lgu:PETRON,...,JETTI,INDEPENDENT:overall,common`.
- **Columns:** `PROVINCE | CITY/MUNICIPALITY | PRODUCT | PETRON | SHELL | CALTEX | PHOENIX | TOTAL | FLYING V | SEAOIL | JETTI | INDEPENDENT | OVERALL RANGE (min - max) | COMMON`.
  - `TOTAL` is the brand TotalEnergies, not a sum.
  - `PTT` became `JETTI` in March 2026, in the same column; within one March/April 2026 file some pages still say PTT. The parser keeps the name page 1 uses.
- **Products:** each city or municipality has a block of 7 rows: RON 100, RON 97, RON 95, RON 91, DIESEL, DIESEL PLUS, KEROSENE.
- **Cells:**
  - A cell is empty, a single price (`70.70`), or a range (`76.1 - 76.5`).
  - Prices are pesos per liter.
  - Overall range and COMMON are DOE's own summary of the row. OVERALL leaves its max blank when the row has one price (`85.90 -`): max = min.
  - Empty cells print as nothing, as `-` (layout area, and every empty OVERALL) or as `0` (Oct 2023 to Feb 2024).
  - Some prices print rounded to whole pesos (Excel shrinks numbers in narrow columns): across the archive, every brand value that falls outside its row's OVERALL range is a whole number within ₱0.50 of the bound (918 cases, none farther). Treat whole-peso values as possibly rounded.
  - Typos are kept as printed and flagged downstream: `8,777.05`, `1,073.50`, `87.588`, `69 - ( 74.25)`.
- **Method:** DOE phones selected stations during the week. These are *prevailing* prices, not every station's price.
- **Coverage varies a lot week to week.** The Nov 24, 2026 report has 128 Cebu cells (vs 192 a week earlier), only 8 COMMON prices, none for Cebu City, and no Madridejos row. Checked against the PDF: that is what DOE printed, not a parse loss. The dashboard never assumes a place or a COMMON price exists in the latest week.
- **Cebu rows:** in the sample, Cebu is on page 2 and has 13 cities and municipalities: Bantayan, Bogo City, Carcar City, Cebu City, Daan Bantayan, Danao City, Lapu-Lapu City, Mandaue City, Madridejos, Naga City, San Remigio, Sta. Fe, Talisay City.
  - Lapu-Lapu and Mandaue are independent cities, but DOE lists them under Cebu. Keep them.
  - The page and the list can change from week to week. Across the archive DOE also listed Barili, Catmon, Pinamungajan, Sibonga and Mantalongon (a barangay of Dalaguete, listed as if it were a municipality). Misspellings seen: "SAN REMEGIO", "Lapu-Lpu City". ("Mandue City" in the Nov 3, 2026 output was a parser bug, not DOE: see gotcha 2.) `dbt/seeds/lgu_aliases.csv` maps these to an `area_name` and the PSGC code of the containing city/municipality.
  - Homonyms elsewhere in the Visayas: Talisay City (Negros Occidental), San Remigio (Antique), Santa Fe (Leyte), Pilar and Carmen (Bohol; Pilar also Capiz), Sogod, Liloan and San Francisco (Southern Leyte). `dbt/seeds/visayas_lgus.csv` (PSGC, all Visayas) is used to spot them.

### Parsing gotchas
How `ingest/parse_pdf.py` handles each one is in its docstrings.
1. **Labels sit mid-block, not on the first row.** Province and city/municipality names are centered in merged cells, so the name prints on a middle row of its block (city names land on the RON 91 row). Assign each label to the block it's vertically centered on, never to "the row it's printed on".
   - Centering is in *physical* space, and rows can differ in height (6.0 vs 8.2 pt on one page), so the parser works in "sheet coordinates": the pages stacked as Excel laid them out.
   - Blocks and provinces run across page breaks. Two print modes are seen: the label printed once, centered on the whole span; or reprinted on each page, centered on that page's part.
   - In layout area, province labels are **top-aligned** (on the province's first row), not centered.
   - When the whole-document solve fails (labels not centered on anything, or no province borders at all), the parser falls back to the Cebu span alone: the run of blocks whose labels are Cebu places around the "Cebu" label, accepted only if the label is centered on it, top-aligned on it, or both ends are names no other Visayas province has. Otherwise the file fails (2 files do, both ending at "Talisay City").
2. **Stray labels print on every page,** at the same coordinates: "Aklan", "Boracay", sometimes "Bacolod City" or "Negros Occidental", and they can overprint a real label ("BBaonratacyaayn" = Bantayan + Boracay). The parser drops label characters that sit at identical coordinates on every page after the first, but only runs of them that stand free at both ends on at least one page: two real labels can share a letter at the same spot ("Cebu City" on page 2 and "Catarman" on page 3 both start with "C" at x 118.8; Dec 1, 2026 failed as "ebu City", and Nov 3 lost the "a" of Mandaue). It then checks every Cebu (province, city/municipality) pair against `dbt/seeds/cebu_lgus.csv` plus `lgu_aliases.csv` and rejects anything that doesn't match.
3. **Empty brand columns are common,** so splitting on spaces misaligns values. Parse by word x-position using pdfplumber, with column edges taken from the vertical cell borders between each page's header words. The edges move a little between pages; double rules ~2 pt apart count as one border.
   - Text runs across cell borders: a long label into PRODUCT ("Kabankalan C|ityRON 91"), "DIESEL PLU|S" into PETRON, and two cells' numbers into one word ("49.27|50.74"). A wide centered range also sticks out of its cell. `_words_by_column` sorts these out; see its docstring.
   - Values to the right of the known columns fail the file, except helper columns headed `row col` (May 2026) and an unlabeled column of small whole numbers (June 2026), which are noted and ignored.
4. **Older reports use different layouts.** Record a `layout_version` per file and keep one parser per layout. Parsing must fail loudly on an unfamiliar layout, never guess. Scanned pages (no text, or a full-page image with an OCR layer) fail with that reason.
5. **Ranges with odd formatting** (`72.6 - 72.91`, `69.3 - 70.16`, a missing side, `79.5 - 87.588`, `69 - ( 74.25)`, `8,777.05`) parse to `price_min` and `price_max`. A single value gets min = max.
6. **Blocks aren't always 7 rows.** A row can be missing (6-product blocks) or repeated (San Remigio, Oct 3 2023: DIESEL PLUS and KEROSENE twice; folded back in, and the repeat must match). Products always appear in order, so a block starts wherever the order restarts. If a block missing its last products were followed by one missing its first, the two would read as one block; two different labels in one block fail the file (only same-name reprints are seen in the archive).
7. **The table can end early or carry extras:** footer text below the last row; the bottom border drawn in pieces; banner rows inside the table ("REGION VII", "Liquid Fuels Price Range", a repeated "Province Cities"); continuation pages without a header row; an LPG price report appended as the last pages (Aug 2023). All handled in `_read_page`.

## Stack

- **Python 3.13 with `uv`:**
  - `httpx` for downloads.
  - `selectolax` (its `lexbor` backend; the old default backend now raises on import) to scrape the index page.
  - `pdfplumber` to parse the PDFs.
  - `duckdb`.
  - `pytest` for tests.
- **Modeling:** dbt with `dbt-duckdb`. dbt isn't installed yet; add it with uv.
- **Dashboard:** Evidence.dev. It builds a static site from SQL and Markdown over DuckDB, and deploys free on Vercel or Netlify. Node is installed.
  - Checked 2026-11-27: `evidence-dev/template` now scaffolds **Evidence Studio** (hosted, account-based, CLI via `curl | sh`). This project uses the open-source `@evidence-dev/evidence` 40.1.8 from npm instead, which still builds a static site (`dashboard/`). It needs `typescript` pinned to 5.4.2.
  - Evidence bundles DuckDB 1.4, which can't open files written by Python's DuckDB 2.x. `ingest.cli export` copies the marts to `data/dashboard.duckdb` in storage format v1.0.0.
  - GitHub Pages uses `basePath: "/Cebu-Fuel-Prices"`. Evidence prepends that path to dynamic links written in Markdown, even when a query returns an absolute HTTPS URL. Render the DOE report link in a Svelte component and test with the production base path. The postbuild script checks the link and search metadata and writes the sitemap.
- **Schedule:** GitHub Actions, run weekly plus a manual trigger.
- **Not Spark:** the data is small (about 13 cities and municipalities × 7 products × 9 brands per week). DuckDB is the right tool; the README should say so plainly.

## Layout (target)

```
ingest/      scrape_index.py, download.py, parse_pdf.py, load.py, cli.py
dbt/         models/{staging,intermediate,marts}, seeds/cebu_lgus.csv, tests
dashboard/   Evidence.dev project
tests/       pytest, fixtures/ (sample PDFs + expected CSV)
data/        raw/ (PDFs, gitignored), parsed/ (committed), warehouse.duckdb + dashboard.duckdb (gitignored)
manifest.csv one row per downloaded file (committed)
```

## Data model

- **`raw.files`** (written to `manifest.csv`): `file_id` (sha256), `source_url`, `index_label` ("November 17 to 23"), `week_start`, `week_end`, `downloaded_at`, `layout_version`, `parse_status`.
- **`raw.price_cells`:** one row per non-empty cell, containing `file_id`, `page`, `province`, `lgu`, `product`, `brand` (or `OVERALL` or `COMMON`), `raw_text`, `price_min`, `price_max`. Filter to Cebu at load time, but keep the raw text. As built: the parser also writes `area` (canonical place name; usually the city/municipality, sometimes a barangay such as Mantalongon) and `psgc_code` (of the containing city/municipality).
- **staging:** cleaned names for cities and municipalities, products and brands; PSGC codes joined from the seed; typed week dates.
- **marts:**
  - `fct_weekly_price`: city or municipality, product, brand, week, min, max, mid.
  - `fct_weekly_common_price`: DOE's COMMON price.
  - `fct_week_over_week`: change per city/municipality and product.
  - `fct_brand_spread`: cheapest vs most expensive brand per city/municipality and week.
  - `dim_lgu`, `dim_product`, `dim_brand`.

**dbt tests:**
- Keys aren't null.
- Each combination of week, city/municipality, product and brand is unique.
- `price_min <= price_max`.
- Prices fall between ₱30 and ~~₱150~~ **₱200** per liter (corrected: diesel and kerosene reached ₱164 in March–April 2026). Out-of-range cells are typos in the source (`8.00`, `6,145`); staging flags them, the marts exclude them, and `dq_cell_issues` lists them.
- Every city and municipality is in the seed.
- No more than one week is missing from the weekly series (`dbt_utils` or a custom test).

## Milestones

Each milestone ends on a check you can run.

1. **Scrape and archive.** List every entry on the index, download each PDF once (skip any whose sha256 is already in the manifest), and record how far back the archive goes.
   *Done when:* running it twice in a row downloads 0 new files, and the oldest available week is written in the README.
   **Done 2026-11-27.** `uv run python -m ingest.cli scrape`: 430 downloaded, second run 0 new. Oldest week 2018-04-03.
2. **Parse the sample.** `parse_pdf.py` turns `tests/fixtures/doe_visayas_2026-11-17.pdf` into Cebu price cells.
   *Done when:* a pytest compares the result against a hand-checked `tests/fixtures/expected_2026-11-17_cebu.csv` (all 13 cities and municipalities, every non-empty cell) and passes. One known value: Cebu City, RON 91, ~~Petron~~ **Shell** is `76.1 - 76.5` (corrected: the text is centered under the SHELL header, x 195.9–211.6 against SHELL's center 203.7; `pdftotext -layout` makes it look like Petron).
   **Done 2026-11-27.** 192 cells, 13 areas; the CSV was checked cell by cell with two independent methods (header-center assignment and pdftotext token order).
3. **Backfill.** Parse every archived PDF and add a parser for each new layout you find.
   *Done when:* every file in the manifest is `parse_status = ok`, or `failed` with a written reason, with zero silent skips. A fixture test exists for each layout.
   **Done 2026-11-27.** `uv run python -m ingest.cli parse`: 189 ok, 2 no_cebu (the Bohol-only reports), 239 failed with a reason (219 scans without text, 19 scans with an OCR layer, 1 unknown 2019 "QUADRANT" layout). Fixtures: one per layout version plus two for hard cases (`tests/test_parse_pdf.py`). Coverage of parsed weeks: continuous from 2023-02-21 (2023-11-14 is a scan), four weeks in 2019–2021.
4. **Warehouse.** Load into DuckDB, run the dbt models and seeds.
   *Done when:* `dbt build` passes with all tests on the full backfill.
   **Done 2026-11-27.** `cd dbt && uv run dbt build --profiles-dir .`: PASS=69 (5 seeds, 13 models, 51 tests). Models as planned plus `dim_week`, `dq_cell_issues`; PTT and JETTI are one brand series (`brand_key = PTT_JETTI`). The missing-weeks test fails on two *published* weeks in a row we couldn't parse, from 2023-02-21 on; weeks DOE never published are shown on the dashboard, not failed.
5. **Dashboard.** Evidence pages:
   - this week's prices by city and municipality (map or table)
   - price history by product
   - brand spread
   - a "fill-up cost" calculator
   - a data-quality page: files parsed, failures, weeks missing
   *Done when:* it's deployed at a public URL and rebuilt from the warehouse.
   **Done 2026-11-28.** Live at https://zenthiccc.github.io/Cebu-Fuel-Prices/ (GitHub Pages, deployed by the weekly workflow). A cold load of `/brands/` works on Pages; the earlier "Failed to fetch" was the local `http.server` only.
   **Updated 2026-12-19.** All home page cards use the latest week with Cebu prices. For each Cebu City fuel, show COMMON when available, otherwise the OVERALL range or single price, otherwise "Not reported". Only compare COMMON prices and label the earlier week. The lowest RON 91 card uses the minimum OVERALL price across Cebu and lists all tied places. The city table stays COMMON-only.
6. **Schedule.** A GitHub Actions workflow runs weekly (Friday, since the Nov 17–23 report was online by Nov 27) plus on manual trigger. It runs scrape → parse → dbt build → dashboard deploy, and the run fails if any dbt test fails.
   *Done when:* a scheduled run picks up a new week on its own.
   **Running since 2026-11-28:** `.github/workflows/weekly.yml` (Fridays 02:00 UTC + manual + on push to `main` touching data, ingest, dbt, dashboard or the workflow; added 2026-12-08 after the Dec 1 parser fix sat undeployed because a push rebuilt nothing), repo `zenthiccc/Cebu-Fuel-Prices`, Pages source GitHub Actions. **Done by 2026-12-18.** [Scheduled run 50250560074](https://github.com/zenthiccc/Cebu-Fuel-Prices/actions/runs/50250560074) downloaded one new report, committed the Dec 15–21 prices in `1cf7976` and deployed successfully. CI keeps no raw PDFs: it downloads only new ones, runs `parse --new`, and commits `manifest.csv` + `data/parsed/` back. A new report that fails to parse still gets committed and deployed, then the last job (`new-reports-parsed`) fails the run so it gets noticed the same week.
7. **README.** Architecture diagram, why DuckDB and not Spark, the parsing gotchas above, screenshots or a GIF, and one result with a number (for example "Cebu City RON 91 rose ₱X since <month>").
   **Done 2026-11-27;** GIF added 2026-11-28 (`docs/screenshots/tour.gif`, from the live site). Result used: Cebu City diesel common price ₱55.95 (Feb 24, 2026) → ₱149.50 (Apr 7, 2026), both checked against the PDFs.

8. **MCP server.** A Model Context Protocol server over the marts, so AI assistants can answer price questions from tested data (`mcp-server/`, package `cebu-fuel-mcp`, registry name `io.github.zenthiccc/cebu-fuel-prices`).
   *Done when:* the tools answer correctly against the real marts from a real MCP client over stdio and HTTP, the weekly run publishes the data file and runs the server's contract tests, and it is published to the MCP Registry.
   **Done 2026-12-20.** Official Python SDK `mcp` 2.4 (`MCPServer`), 8 read-only tools with output schemas, 3 resources, 1 prompt, stdio + stateless Streamable HTTP, Dockerfile. Data: `dashboard/build/data/cebu-fuel-prices.duckdb` on Pages (live since the 2026-12-20 weekly run; the server caches it per user, revalidates by ETag every 6 h and validates its schema before use). `REQUIRED_COLUMNS` in `mcp-server/src/cebu_fuel_mcp/data.py` lists every mart column the server reads, so rename a mart column there too. 77 tests (Python 3.11–3.13); headless Claude Code answered 6 questions correctly with citations. **Released 0.1.1** as the multi-arch image `ghcr.io/zenthiccc/cebu-fuel-mcp` (amd64 + arm64; 0.1.0 was amd64 only), listed in the official MCP Registry as `io.github.zenthiccc/cebu-fuel-prices`, by `.github/workflows/mcp-release.yml` on tag `mcp-v*`. Checked by running the public image on an Apple Silicon Mac against the live data. **Optional later:** PyPI (add a trusted publisher on pypi.org, set repo variable `PUBLISH_PYPI=true`, add the pypi package to `server.json`), and a hosted HTTP deployment.

## Rules for collecting the data
- Only fetch HTTPS links and redirects on doe.gov.ph and the two report hosts above. Limit responses to 32 MiB. Reject incomplete PDF envelopes, unreadable or empty page trees and non-PDF responses before writing the manifest so the next run can retry them. Keep duplicate URL-to-hash mappings in `data/report_aliases.json`.
- A partial scrape (exit 3) lets CI parse, validate and commit successful downloads and aliases, then fails the run after deployment. A blocked request (exit 2) stops collection immediately. A failed scrape without progress (exit 1) halts the pipeline.
- Fetch politely: at most one index crawl per run, about 1 request per second, and a plain, honest User-Agent naming the project. Never download a file the manifest already has.
- If a request gets 403, a captcha or a login wall, stop and report it. Don't try to get around it.
- Keep raw PDFs out of git (about 360 KB each). Disk space on this Mac is limited, so keep only `data/raw/` locally. Publish the cleaned data as Parquet or CSV, either as a GitHub Release or committed if it's small. As built: the parsed cells are committed as `data/parsed/<sha256>.csv` (3.7 MB, ~25 KB a week), so CI never re-downloads old PDFs.

## Notes on sources outside the current scope (checked 2026-11-27)
- **DA food prices:** the national weekly PDF covers Metro Manila markets only. Region 7 publishes price indexes in SharePoint folders, linked from `rfo7.da.gov.ph/index.php/price-watch-2/`, which may need a sign-in. Not usable until checked in a browser.
- **PSA OpenSTAT (inflation):** returns HTTP 403 to automated requests. Check in a browser before planning anything with it.
- **BSP exchange rates:** XLSX downloads at `bsp.gov.ph/statistics/external/pesodollar.xlsx`. The interactive database was down. Fine to add after milestone 5, together with Brent crude (EIA or FRED) for a next-week price estimate.

## Open questions
- ~~How far back does the new DOE index go?~~ Answered: to 2018-04-03 (430 reports), but only reports from 2023-02-21 on are text PDFs.
- ~~Did the PDF layout change across years?~~ Answered: yes, four formats (see "Formats over time").
- How long after a week ends does DOE post the report? `first_seen_at` is logged; every file so far was first seen during the 2026-11-27 backfill, so the weekly runs will measure it.
- Could the 2018–2022 scans be recovered? It would need OCR plus a check against DOE's row summaries; out of scope until asked for.
- The 2019 "QUADRANT" report (2019-06-12) is a one-off layout, left failed.
