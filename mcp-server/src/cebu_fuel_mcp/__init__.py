"""MCP server for weekly Cebu fuel prices from DOE's Visayas reports."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("cebu-fuel-mcp")
except PackageNotFoundError:  # running from a source tree without installing
    __version__ = "0.0.0"
