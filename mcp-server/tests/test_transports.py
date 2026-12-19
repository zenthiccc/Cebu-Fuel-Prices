"""End to end: the installed command, spoken to over stdio and over Streamable HTTP."""

import socket
import subprocess
import sys
import time

import httpx
import pytest
from mcp import Client, StdioServerParameters

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def test_stdio(db_path):
    params = StdioServerParameters(command=sys.executable, args=["-m", "cebu_fuel_mcp", "--db", str(db_path)])
    async with Client(params) as client:
        result = await client.call_tool("rank_areas_by_price", {"product": "DIESEL", "limit": 1})
    assert result.structured_content["areas"][0]["area"] == "Lapu-Lapu City"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def http_server(db_path):
    port = _free_port()
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "cebu_fuel_mcp",
            "--transport",
            "streamable-http",
            "--port",
            str(port),
            "--db",
            str(db_path),
            "--log-level",
            "WARNING",
        ],
    )
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(f"{base}/healthz", timeout=0.5).status_code == 200:
                break
        except httpx.TransportError:
            time.sleep(0.1)
    else:
        proc.kill()
        pytest.fail("the HTTP server didn't start")
    yield base
    proc.terminate()
    proc.wait(timeout=10)


async def test_streamable_http(http_server):
    async with Client(f"{http_server}/mcp") as client:
        tools = await client.list_tools()
        result = await client.call_tool("estimate_fill_up_cost", {"product": "DIESEL", "liters": 40})
    assert len(tools.tools) == 8
    assert result.structured_content["cost_typical"] == 2480.0


def test_health_endpoint(http_server):
    body = httpx.get(f"{http_server}/healthz").json()
    assert body["status"] == "ok" and body["data_stale"] is False


def test_dns_rebinding_protection_on_loopback(http_server):
    init = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}},
    }
    headers = {"accept": "application/json, text/event-stream", "content-type": "application/json"}
    ok = httpx.post(f"{http_server}/mcp", json=init, headers=headers)
    evil = httpx.post(f"{http_server}/mcp", json=init, headers={**headers, "host": "evil.example"})
    origin = httpx.post(f"{http_server}/mcp", json=init, headers={**headers, "origin": "https://evil.example"})
    assert ok.status_code == 200
    assert evil.status_code in (400, 403, 421)
    assert origin.status_code in (400, 403)
