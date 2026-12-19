# Cebu Fuel Prices

Weekly ELT pipeline: DOE Visayas pump-price PDFs → parsed price cells (Cebu only) → DuckDB + dbt → Evidence.dev dashboard.

- **Start every session with [PLAN.md](./PLAN.md).** It holds the verified source facts, the parsing gotchas, the data model and the milestones. Work the next unfinished milestone and finish on its check.
- When a source fact or a gotcha turns out to be wrong, fix it in PLAN.md in the same change, so the plan stays the one place the truth lives.
- Python runs through `uv` (`uv run ...`, `uv add ...`).
- Parser changes land with a fixture test: a sample PDF in `tests/fixtures/` plus a hand-checked expected CSV.
- Collect data politely, as described in PLAN.md → Rules for collecting the data. On a 403, captcha or login wall, stop and report it.
- `mcp-server/` is a separate uv project (the MCP server). Run its checks from that folder: `uv run pytest`, `uv run ruff check .`. When a dbt mart column it reads changes, update `REQUIRED_COLUMNS` in `mcp-server/src/cebu_fuel_mcp/data.py` and its queries in the same change; `mcp-server/tests/test_contract.py` runs against the real marts in the weekly workflow.
