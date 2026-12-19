# Remote (Streamable HTTP) deployment of the server. Build from this folder:
#   docker build -t cebu-fuel-mcp . && docker run -p 8080:8080 cebu-fuel-mcp
FROM python:3.13-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.13-slim
LABEL io.modelcontextprotocol.server.name="io.github.zenthiccc/cebu-fuel-prices" \
      org.opencontainers.image.source="https://github.com/zenthiccc/Cebu-Fuel-Prices" \
      org.opencontainers.image.description="MCP server for weekly Cebu fuel prices from DOE reports" \
      org.opencontainers.image.licenses="MIT"
RUN useradd --create-home --uid 10001 app
COPY --from=build --chown=app:app /app/.venv /app/.venv
USER app
# Streamable HTTP by default, for hosting; `--transport stdio` (as the MCP Registry entry passes)
# makes it a local stdio server: docker run -i --rm ghcr.io/zenthiccc/cebu-fuel-mcp --transport stdio
ENV PATH="/app/.venv/bin:$PATH" \
    MCP_TRANSPORT=streamable-http \
    HOST=0.0.0.0 \
    PORT=8080 \
    CEBU_FUEL_CACHE_DIR=/home/app/.cache/cebu-fuel-mcp \
    PYTHONUNBUFFERED=1
EXPOSE 8080
# Health: GET /healthz (configure it on the hosting platform; a stdio container has no HTTP port).
ENTRYPOINT ["cebu-fuel-mcp"]
