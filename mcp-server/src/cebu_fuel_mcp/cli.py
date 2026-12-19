"""Command line: `cebu-fuel-mcp` serves over stdio; `--transport streamable-http` serves over HTTP."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from . import __version__
from .data import DEFAULT_DATA_URL, DEFAULT_REFRESH_HOURS, DataStore

LOOPBACK = ("127.0.0.1", "localhost", "::1")


def _split(value: str | None) -> list[str]:
    return [v.strip() for v in (value or "").split(",") if v.strip()]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    env = os.environ
    p = argparse.ArgumentParser(prog="cebu-fuel-mcp", description=__doc__)
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("--transport", choices=["stdio", "streamable-http"], default=env.get("MCP_TRANSPORT", "stdio"))
    p.add_argument("--host", default=env.get("HOST", "127.0.0.1"), help="HTTP bind address (default 127.0.0.1)")
    p.add_argument("--port", type=int, default=int(env.get("PORT", "8000")), help="HTTP port (default $PORT or 8000)")
    p.add_argument(
        "--db",
        type=Path,
        default=env.get("CEBU_FUEL_DB"),
        help="Read this local DuckDB file instead of downloading the published data",
    )
    p.add_argument("--data-url", default=env.get("CEBU_FUEL_DATA_URL", DEFAULT_DATA_URL))
    p.add_argument(
        "--refresh-hours",
        type=float,
        default=float(env.get("CEBU_FUEL_REFRESH_HOURS", DEFAULT_REFRESH_HOURS)),
        help="Re-check the published data after this many hours",
    )
    p.add_argument(
        "--allowed-hosts",
        default=env.get("CEBU_FUEL_ALLOWED_HOSTS"),
        help="Comma-separated Host headers to accept over HTTP, e.g. 'fuel.example.com'",
    )
    p.add_argument(
        "--allowed-origins",
        default=env.get("CEBU_FUEL_ALLOWED_ORIGINS"),
        help="Comma-separated browser Origins to accept over HTTP",
    )
    p.add_argument("--log-level", default=env.get("LOG_LEVEL", "INFO"))
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    # stdout carries the protocol over stdio, so logs always go to stderr.
    logging.basicConfig(
        level=args.log_level.upper(), stream=sys.stderr, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    log = logging.getLogger("cebu_fuel_mcp")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # one INFO line per request is noise

    from .server import build_server

    store = DataStore(
        db_path=args.db.expanduser() if args.db else None, data_url=args.data_url, refresh_hours=args.refresh_hours
    )
    server = build_server(store)
    try:
        if args.transport == "stdio":
            server.run("stdio")
            return 0

        from mcp.server.transport_security import TransportSecuritySettings

        hosts, origins = _split(args.allowed_hosts), _split(args.allowed_origins)
        if hosts:
            security = TransportSecuritySettings(allowed_hosts=hosts, allowed_origins=origins)
        elif args.host in LOOPBACK:
            security = None  # the SDK turns on DNS rebinding protection for loopback addresses
        else:
            log.warning(
                "serving on %s without --allowed-hosts: Host and Origin headers aren't checked. "
                "Fine behind a proxy for public, read-only data; set it for anything else.",
                args.host,
            )
            security = TransportSecuritySettings(enable_dns_rebinding_protection=False)
        # Stateless + JSON responses: every request stands alone, so any number of replicas can serve it.
        server.run(
            "streamable-http",
            host=args.host,
            port=args.port,
            stateless_http=True,
            json_response=True,
            transport_security=security,
        )
        return 0
    finally:
        store.close()
