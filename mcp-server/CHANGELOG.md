# Changelog

All notable changes to `cebu-fuel-mcp`. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [semantic versioning](https://semver.org/).

## [0.1.1] - 2026-12-20

### Fixed
- The Docker image is now built for linux/amd64 and linux/arm64, so it runs natively on Apple Silicon and ARM servers (0.1.0 was amd64 only).

## [0.1.0] - 2026-12-20

### Added
- Eight read-only tools: `list_areas`, `get_latest_prices`, `get_price_history`, `compare_brands`, `rank_areas_by_price`, `estimate_fill_up_cost`, `get_weekly_changes`, `get_data_coverage`. Every tool has typed inputs (fuels as an enum), a structured output schema and read-only annotations.
- Resources `cebu-fuel://about`, `cebu-fuel://areas`, `cebu-fuel://products` and the prompt `weekly_fuel_briefing`.
- stdio transport (default) and stateless Streamable HTTP (`--transport streamable-http`) with DNS rebinding protection, a `/healthz` route and a Dockerfile.
- Released as the Docker image `ghcr.io/zenthiccc/cebu-fuel-mcp` and listed in the MCP Registry as `io.github.zenthiccc/cebu-fuel-prices`.
- Data from the pipeline's published DuckDB file, cached per user, revalidated with ETags, and validated before use; `CEBU_FUEL_DB` reads a local copy instead.
