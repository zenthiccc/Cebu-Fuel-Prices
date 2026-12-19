"""The MCP surface, through the SDK's in-process client: what a host such as Claude or Codex sees."""

import json

import pytest
from mcp import Client

from cebu_fuel_mcp.models import PRODUCTS

pytestmark = pytest.mark.anyio

TOOLS = {
    "list_areas",
    "get_latest_prices",
    "get_price_history",
    "compare_brands",
    "rank_areas_by_price",
    "estimate_fill_up_cost",
    "get_weekly_changes",
    "get_data_coverage",
}


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def test_server_identifies_itself(server):
    async with Client(server) as client:
        tools = await client.list_tools()
    assert server.name == "cebu-fuel-prices"
    assert "PHP/L" in server.instructions
    assert {t.name for t in tools.tools} == TOOLS


async def test_every_tool_is_read_only_documented_and_typed(server):
    async with Client(server) as client:
        tools = (await client.list_tools()).tools
    for tool in tools:
        assert tool.annotations.read_only_hint is True, tool.name
        assert tool.annotations.open_world_hint is False, tool.name
        assert tool.title, tool.name
        assert len(tool.description) > 40, tool.name
        assert tool.output_schema and tool.output_schema["type"] == "object", tool.name


async def test_product_argument_is_an_enum_in_the_schema(server):
    async with Client(server) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    schema = tools["get_price_history"].input_schema
    assert schema["properties"]["product"]["enum"] == list(PRODUCTS)
    assert set(schema["required"]) == {"area", "product"}


async def test_tool_returns_structured_and_text_content(server):
    async with Client(server) as client:
        result = await client.call_tool("get_latest_prices", {"area": "Cebu", "product": "DIESEL"})
    assert not result.is_error
    data = result.structured_content
    assert data["area"] == "Cebu City"
    assert data["week"]["week_start"] == "2025-02-11"
    assert data["products"][0]["common_price"] == 62.0
    assert json.loads(result.content[0].text)["area"] == "Cebu City"  # for hosts that only read text


async def test_bad_input_is_a_tool_error_the_model_can_read(server):
    async with Client(server) as client:
        result = await client.call_tool("get_latest_prices", {"area": "Davao"})
    assert result.is_error
    assert "not a place in Cebu" in result.content[0].text
    assert "list_areas" in result.content[0].text


async def test_schema_violations_are_rejected(server):
    async with Client(server) as client:
        bad_product = await client.call_tool("compare_brands", {"area": "Cebu City", "product": "UNLEADED"})
        bad_limit = await client.call_tool("rank_areas_by_price", {"product": "DIESEL", "limit": 500})
    assert bad_product.is_error and bad_limit.is_error


async def test_dates_are_parsed_from_iso_strings(server):
    async with Client(server) as client:
        result = await client.call_tool(
            "compare_brands", {"area": "Cebu City", "product": "DIESEL", "week": "2025-02-06"}
        )
    assert result.structured_content["week"]["week_start"] == "2025-02-04"


async def test_coverage_reports_where_the_data_came_from(server):
    async with Client(server) as client:
        result = await client.call_tool("get_data_coverage", {})
    assert result.structured_content["data_origin"] == "local file"
    assert result.structured_content["data_is_stale"] is False


async def test_resources(server):
    async with Client(server) as client:
        listed = {str(r.uri) for r in (await client.list_resources()).resources}
        about = await client.read_resource("cebu-fuel://about")
        areas = await client.read_resource("cebu-fuel://areas")
        products = await client.read_resource("cebu-fuel://products")
    assert listed == {"cebu-fuel://about", "cebu-fuel://areas", "cebu-fuel://products"}
    assert "prevailing prices" in about.contents[0].text
    assert json.loads(areas.contents[0].text)["areas"][0]["area_name"] == "Cebu City"
    assert [p["product"] for p in json.loads(products.contents[0].text)] == list(PRODUCTS)


async def test_briefing_prompt(server):
    async with Client(server) as client:
        prompts = (await client.list_prompts()).prompts
        prompt = await client.get_prompt("weekly_fuel_briefing", {"area": "Mandaue City"})
    assert [p.name for p in prompts] == ["weekly_fuel_briefing"]
    text = prompt.messages[0].content.text
    assert "Mandaue City" in text and "get_latest_prices" in text


async def test_missing_data_is_a_clear_tool_error(tmp_path):
    from cebu_fuel_mcp.data import DataStore
    from cebu_fuel_mcp.server import build_server

    server = build_server(DataStore(db_path=tmp_path / "nope.duckdb"))
    async with Client(server) as client:
        result = await client.call_tool("list_areas", {})
    assert result.is_error
    assert "isn't available" in result.content[0].text
