"""The MCP server: eight read-only tools, three resources and one prompt over the price data."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from typing import Annotated, Literal, TypeVar

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from . import __version__, queries
from .data import DataStore, DataUnavailableError
from .models import (
    PRODUCTS,
    AreaList,
    AreaRanking,
    BrandComparison,
    Coverage,
    FillUpCost,
    LatestPrices,
    PriceChanges,
    PriceHistory,
    Product,
)

T = TypeVar("T")

INSTRUCTIONS = f"""\
Weekly retail fuel prices for Cebu province, Philippines, from the Department of Energy's (DOE) Visayas \
price-monitoring reports. Prices are pesos per liter (PHP/L). Data is weekly, continuous from February 2023, \
and updated every Friday.

- Products: {", ".join(PRODUCTS)}. In the Philippines "unleaded" or "regular" usually means RON 91 and \
"premium" RON 95.
- Places: Cebu's cities and municipalities, including Lapu-Lapu and Mandaue. "Cebu" alone means Cebu City. \
Call list_areas if a name is rejected.
- Coverage varies: a place or DOE's COMMON price can be missing from the newest report. Tools then return the \
last week that place was reported and say how many weeks behind it is. Mention that to the user.
- Cite the week (week_start to week_end) and report_url when you state a price.
- These are prevailing prices from DOE's phone survey of stations, not every station's price.
"""

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)

AreaArg = Annotated[str, Field(description="City or municipality in Cebu, e.g. 'Cebu City', 'Mandaue', 'Lapu-Lapu'")]
WeekArg = Annotated[date | None, Field(description="Any date in the report week (YYYY-MM-DD); omit for the newest")]


def build_server(store: DataStore) -> MCPServer:
    mcp = MCPServer(
        name="cebu-fuel-prices",
        title="Cebu Fuel Prices",
        description="Weekly pump prices across Cebu, Philippines, from DOE's Visayas reports",
        instructions=INSTRUCTIONS,
        website_url="https://zenthiccc.github.io/Cebu-Fuel-Prices/",
        version=__version__,
    )

    def run(fn: Callable[[queries.Cursor], T]) -> T:
        """Run a query on a fresh cursor; expected failures become tool errors the model can read."""
        try:
            cur = store.cursor()
        except DataUnavailableError as exc:
            raise ToolError(f"The price data isn't available right now: {exc}") from exc
        try:
            return fn(cur)
        except queries.InvalidInput as exc:
            raise ToolError(str(exc)) from exc
        finally:
            cur.close()

    @mcp.tool(title="List Cebu places", annotations=READ_ONLY)
    def list_areas(
        reported_only: Annotated[bool, Field(description="Only places DOE has reported prices for")] = True,
    ) -> AreaList:
        """List the cities and municipalities in Cebu that DOE reports on, with how many weeks each appears in.

        Use it to find valid place names and to see which places have enough data for a trend.
        """
        return run(lambda cur: queries.list_areas(cur, reported_only))

    @mcp.tool(title="Latest prices in a place", annotations=READ_ONLY)
    def get_latest_prices(
        area: AreaArg,
        product: Annotated[Product | None, Field(description="One fuel; omit for every fuel")] = None,
    ) -> LatestPrices:
        """Get the most recent fuel prices for one place in Cebu: DOE's COMMON price, the overall range and each
        brand's price.

        Returns the newest week that place was reported (check weeks_behind_latest).
        """
        return run(lambda cur: queries.latest_prices(cur, area, product))

    @mcp.tool(title="Price history", annotations=READ_ONLY)
    def get_price_history(
        area: AreaArg,
        product: Product,
        start_date: Annotated[date | None, Field(description="First week to include (YYYY-MM-DD)")] = None,
        end_date: Annotated[date | None, Field(description="Last week to include (YYYY-MM-DD)")] = None,
        brand: Annotated[
            str | None,
            Field(
                description="One brand, e.g. 'Petron', 'Shell', 'Caltex', 'Seaoil', "
                "'Phoenix', 'Jetti', 'Independent'; omit for all brands"
            ),
        ] = None,
    ) -> PriceHistory:
        """Get the weekly price series for one fuel in one place, with the lowest, highest and overall change.

        Use it for trends ("how much has diesel gone up since March?"). Without a brand the series is DOE's
        COMMON price (or the middle of the overall range when there is none).
        """
        return run(lambda cur: queries.price_history(cur, area, product, start_date, end_date, brand))

    @mcp.tool(title="Compare brands", annotations=READ_ONLY)
    def compare_brands(area: AreaArg, product: Product, week: WeekArg = None) -> BrandComparison:
        """Compare brands' prices for one fuel in one place in one week, cheapest first, with the spread."""
        return run(lambda cur: queries.compare_brands(cur, area, product, week))

    @mcp.tool(title="Rank places by price", annotations=READ_ONLY)
    def rank_areas_by_price(
        product: Product,
        week: WeekArg = None,
        order: Annotated[Literal["cheapest", "priciest"], Field(description="Cheapest or priciest first")] = "cheapest",
        limit: Annotated[int, Field(ge=1, le=60, description="How many places to return")] = 10,
    ) -> AreaRanking:
        """Rank Cebu's places by price for one fuel in one week ("where is diesel cheapest this week?")."""
        return run(lambda cur: queries.rank_areas(cur, product, week, order, limit))

    @mcp.tool(title="Fill-up cost", annotations=READ_ONLY)
    def estimate_fill_up_cost(
        product: Product,
        liters: Annotated[float, Field(gt=0, le=10_000, description="Liters to buy")],
        area: AreaArg = "Cebu City",
    ) -> FillUpCost:
        """Estimate what a fill-up costs at the latest prices in a place: low, high and typical (COMMON) cost."""
        return run(lambda cur: queries.fill_up_cost(cur, product, liters, area))

    @mcp.tool(title="Week-over-week changes", annotations=READ_ONLY)
    def get_weekly_changes(
        product: Annotated[Product | None, Field(description="One fuel; omit for every fuel")] = None,
        area: Annotated[str | None, Field(description="One place; omit for every place")] = None,
        limit: Annotated[int, Field(ge=1, le=200, description="Most changes to return")] = 20,
    ) -> PriceChanges:
        """Get the latest week-over-week changes in DOE's COMMON price, largest moves first."""
        return run(lambda cur: queries.weekly_changes(cur, product, area, limit))

    @mcp.tool(title="Data coverage and freshness", annotations=READ_ONLY)
    def get_data_coverage() -> Coverage:
        """Describe the data: which weeks are covered, the newest report, how fresh the server's copy is, and the
        caveats to mention when quoting prices."""
        status = store.status()
        return run(lambda cur: queries.coverage(cur, status.origin, status.checked_at, status.stale))

    # --- resources ---------------------------------------------------------------------------

    @mcp.resource("cebu-fuel://about", title="About this data", mime_type="text/markdown")
    def about() -> str:
        """Where the data comes from, how it is built, and how to read it."""
        caveats = "\n".join(f"- {c}" for c in queries.CAVEATS)
        return f"""# Cebu Fuel Prices

Source: the Department of Energy's weekly Visayas pump-price reports
(https://doe.gov.ph/data-and-prices/liquid-fuels/retail-pump-prices/visayas-pump-prices).
The PDFs are parsed into a DuckDB warehouse with dbt data tests, rebuilt every Friday by
https://github.com/zenthiccc/Cebu-Fuel-Prices. Dashboard: https://zenthiccc.github.io/Cebu-Fuel-Prices/

## How to read the prices
- Pesos per liter. Each report covers one week, usually Tuesday to Monday.
- COMMON: DOE's most common price for a product in a place. OVERALL: the lowest and highest price found.
- Brand prices are ranges of what DOE's surveyed stations of that brand charged.

## Caveats
{caveats}
"""

    @mcp.resource("cebu-fuel://areas", title="Cebu places", mime_type="application/json")
    def areas_resource() -> str:
        """Every place DOE has reported prices for, with PSGC codes and weeks reported."""
        return run(lambda cur: queries.list_areas(cur).model_dump_json(indent=2))

    @mcp.resource("cebu-fuel://products", title="Fuel products", mime_type="application/json")
    def products_resource() -> str:
        """The seven fuels DOE reports, in its order."""
        return run(
            lambda cur: json.dumps(
                [
                    {"product": p, "group": g}
                    for p, g in cur.execute(
                        "select product, product_group from marts.dim_product order by sort_order"
                    ).fetchall()
                ],
                indent=2,
            )
        )

    # --- prompts -----------------------------------------------------------------------------

    @mcp.prompt(title="Weekly fuel briefing")
    def weekly_fuel_briefing(area: str = "Cebu City") -> str:
        """A short briefing on this week's fuel prices in one place, with changes and the cheapest brands."""
        return (
            f"Write a short briefing on fuel prices in {area}, Cebu, for a driver.\n"
            f"1. Call get_latest_prices for {area}. If weeks_behind_latest is above 0, say the place is missing "
            "from the newest DOE report and give the week the prices are from.\n"
            f"2. Call get_weekly_changes for {area} and report what moved since the previous report.\n"
            f"3. Call compare_brands for {area} with DIESEL and RON 91, and name the cheapest brand for each.\n"
            "4. Keep it under 150 words, give prices in PHP per liter, and end with the report week and link."
        )

    @mcp.custom_route("/healthz", methods=["GET"], include_in_schema=False)
    async def healthz(request):  # pragma: no cover - exercised by the HTTP smoke test
        from starlette.responses import JSONResponse

        status = store.status()
        return JSONResponse({"status": "ok", "version": __version__, "data_stale": status.stale})

    return mcp
