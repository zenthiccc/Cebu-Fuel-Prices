# cebu-fuel-mcp

An [MCP](https://modelcontextprotocol.io) server that lets AI assistants answer questions about fuel prices in Cebu, Philippines: "Where is diesel cheapest this week?", "How much has RON 91 gone up in Mandaue since March?", "What does a 40-liter fill-up cost in Cebu City?"

The data is the Department of Energy's (DOE) weekly Visayas price-monitoring reports, parsed and tested by the [Cebu Fuel Prices](https://github.com/zenthiccc/Cebu-Fuel-Prices) pipeline and rebuilt every Friday. Prices are pesos per liter, weekly, continuous from February 2023, for the cities and municipalities of Cebu province.

<!-- mcp-name: io.github.zenthiccc/cebu-fuel-prices -->

## Tools

All tools are read-only. They take typed arguments (the seven fuels are an enum) and return structured JSON with an output schema. Each price comes with its report week and a link to DOE's PDF, so the assistant can cite it.

| Tool | Answers |
|---|---|
| `get_latest_prices(area, product?)` | DOE's COMMON price, the overall range and each brand's price in a place, for the newest week that place was reported |
| `get_price_history(area, product, start_date?, end_date?, brand?)` | The weekly series with lowest, highest and overall change |
| `compare_brands(area, product, week?)` | Brands cheapest first, with the spread |
| `rank_areas_by_price(product, week?, order?, limit?)` | The cheapest (or priciest) places for a fuel in a week |
| `estimate_fill_up_cost(product, liters, area?)` | Low, high and typical cost of a fill-up at the latest prices |
| `get_weekly_changes(product?, area?, limit?)` | The latest week-over-week moves in DOE's COMMON price |
| `list_areas(reported_only?)` | Valid place names, with how many weeks each is reported |
| `get_data_coverage()` | Weeks covered, newest report, freshness of the server's copy, caveats |

Also exposed:
- **Resources:** `cebu-fuel://about` (methodology and caveats), `cebu-fuel://areas`, `cebu-fuel://products`.
- **Prompt:** `weekly_fuel_briefing(area)`.

The tools accept the place names people actually type ("Cebu", "lapulapu", "Sta. Fe"). Errors say what would work, for example "Did you mean Mandaue City? Call list_areas for every name."

## Use it

It's listed in the [MCP Registry](https://registry.modelcontextprotocol.io) as `io.github.zenthiccc/cebu-fuel-prices`. There are two ways to run it, and on first use the server downloads about 3 MB of data:
- with [`uv`](https://docs.astral.sh/uv/), from this repository;
- with Docker, from `ghcr.io/zenthiccc/cebu-fuel-mcp`.

**Claude Code**
```sh
claude mcp add cebu-fuel -- uvx --from "git+https://github.com/zenthiccc/Cebu-Fuel-Prices#subdirectory=mcp-server" cebu-fuel-mcp
# or with Docker:
claude mcp add cebu-fuel -- docker run -i --rm ghcr.io/zenthiccc/cebu-fuel-mcp --transport stdio
```

In the configs below, `uvx cebu-fuel-mcp` is the short form once the package is on PyPI. Until then, use the `--from` form above.

**Codex CLI** (`~/.codex/config.toml`)
```toml
[mcp_servers.cebu-fuel]
command = "uvx"
args = ["cebu-fuel-mcp"]
```

**Claude Desktop, Cursor, Gemini CLI** (`claude_desktop_config.json`, `.cursor/mcp.json`, `~/.gemini/settings.json`)
```json
{ "mcpServers": { "cebu-fuel": { "command": "uvx", "args": ["cebu-fuel-mcp"] } } }
```

**VS Code** (`.vscode/mcp.json`)
```json
{ "servers": { "cebu-fuel": { "type": "stdio", "command": "uvx", "args": ["cebu-fuel-mcp"] } } }
```

Try it with the [MCP Inspector](https://github.com/modelcontextprotocol/inspector): `npx @modelcontextprotocol/inspector uvx cebu-fuel-mcp`.

## Configuration

| Variable / flag | Default | Meaning |
|---|---|---|
| `CEBU_FUEL_DB` / `--db` | none | Read this local DuckDB file (e.g. the pipeline's `data/dashboard.duckdb`) and never touch the network |
| `CEBU_FUEL_DATA_URL` / `--data-url` | the file on GitHub Pages | Where to download the data from (HTTPS only) |
| `CEBU_FUEL_REFRESH_HOURS` / `--refresh-hours` | `6` | How long a downloaded copy is used before it is re-checked |
| `CEBU_FUEL_CACHE_DIR` | the OS user cache folder | Where the downloaded copy lives |
| `--transport` / `MCP_TRANSPORT` | `stdio` | `stdio` or `streamable-http` |
| `--host`, `--port` / `HOST`, `PORT` | `127.0.0.1`, `8000` | HTTP bind address |
| `--allowed-hosts`, `--allowed-origins` | none | Host and Origin headers to accept over HTTP (DNS rebinding protection) |

## How the data stays current and correct

```mermaid
flowchart LR
    doe["DOE weekly PDFs"] --> pipe["Pipeline (Fridays)<br/>parse → DuckDB → dbt tests"]
    pipe -->|"marts → cebu-fuel-prices.duckdb"| pages["GitHub Pages"]
    pages -->|"download, then ETag re-check every 6 h"| cache["User cache"]
    cache --> server["cebu-fuel-mcp<br/>read-only DuckDB"]
    server -->|"stdio or Streamable HTTP"| host["Claude, Codex, Cursor, …"]
```

- **The pipeline vouches for the data.** The file is the pipeline's dbt marts, published only after every dbt data test passes. The weekly run also runs this server's test suite against the marts it just built (`tests/test_contract.py`), so a change to the models that would break the server fails the build first.
- **A bad download can't replace good data.** A new download is opened and checked for every table and column the server reads before it becomes the current copy. Anything else is discarded, and the server keeps answering from the previous copy.
- **It works offline.** If the source can't be reached, the server answers from its cached copy, and `get_data_coverage` reports `data_is_stale: true`.
- **The coverage gaps are DOE's, and the tools say so.** DOE's survey covers a changing set of places each week, and its COMMON price is often blank. When a place is missing from the newest report, the tools return its last reported week with `weeks_behind_latest`, and the server's instructions tell the model to mention it.

## Run it remotely

The server speaks stateless Streamable HTTP with JSON responses, so any number of replicas can serve it behind a load balancer.

```sh
docker run -p 8080:8080 -e CEBU_FUEL_ALLOWED_HOSTS=fuel.example.com ghcr.io/zenthiccc/cebu-fuel-mcp
# or build it: docker build -t cebu-fuel-mcp .
# MCP endpoint: http://localhost:8080/mcp   health: /healthz
```

The image runs as a non-root user. Point the platform's health check at `/healthz`. Any container host works (Cloud Run, Fly.io, Render, a VPS). On a loopback address the server checks Host and Origin headers automatically. On a public address, set `CEBU_FUEL_ALLOWED_HOSTS` to the public hostname. The data is public and the tools are read-only, so the server needs no authentication. Put rate limiting in front of it at the platform.

## Develop

```sh
uv sync
uv run pytest            # queries, MCP protocol, data cache, stdio + HTTP end to end, contract
uv run ruff check . && uv run ruff format --check .
CEBU_FUEL_DB=../data/dashboard.duckdb uv run cebu-fuel-mcp   # against the pipeline's local output
```

What the tests cover:
- **Queries:** hand-made marts in `tests/conftest.py`, small enough to check every expected number by eye.
- **MCP protocol:** the server through the SDK's in-process client.
- **Data cache:** downloads through a mock HTTP transport.
- **Transports:** the real stdio and HTTP transports in subprocesses.
- **Contract:** checks against the real marts. These tests run when `../data/dashboard.duckdb` exists.

Releases: bump the version in `pyproject.toml` and `server.json` (including the image tag), update `CHANGELOG.md`, and push a tag `mcp-v<version>`. `.github/workflows/mcp-release.yml` runs the tests and pushes the image to GHCR. It publishes to PyPI with trusted publishing when the repository variable `PUBLISH_PYPI` is `true`. It then publishes `server.json` to the [MCP Registry](https://registry.modelcontextprotocol.io) with GitHub OIDC.

## Data notes

- Prices are DOE's prevailing prices from a weekly phone survey of selected stations, not every station's price.
- Prices DOE printed as whole pesos may be rounded by up to ₱0.50 (`may_be_rounded`).
- Reports before 2023-02-21 are scanned images and aren't included, apart from four weeks in 2019–2021.
- Source: [DOE Visayas pump prices](https://doe.gov.ph/data-and-prices/liquid-fuels/retail-pump-prices/visayas-pump-prices). This project isn't affiliated with DOE.

MIT licensed.
