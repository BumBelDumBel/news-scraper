# The MCP server for any AI host; the run command is the CLI's mcp subcommand.
# Toolchain is uv (AGENTS.md), never pip; the lockfile decides every version.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

ENV UV_LINK_MODE=copy \
    VIRTUAL_ENV=/app/.venv \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Dependencies from the lockfile first: this layer only rebuilds when they change.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY main.py mcp_server.py config.json ./
COPY src/ src/

# Non-root runtime user; export/ is created next to the code on the first save.
RUN useradd --uid 1000 --create-home app && chown -R app:app /app
USER app

EXPOSE 8000
ENTRYPOINT ["python", "main.py"]
CMD ["mcp", "--host", "0.0.0.0", "--port", "8000"]
