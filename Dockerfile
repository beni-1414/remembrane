# Remembrane in one container: the welcome site, the portal, /for-agents.md and the agent API (/api), on port 8790.
#
#   docker compose up --build            # see compose.yaml; or:
#   docker build -t remembrane . && docker run -p 127.0.0.1:8790:8790 -v remembrane-state:/state remembrane
#
# The store lives in /state (a volume). By default the container serves Natalie's synthetic demo account; set
# REMEMBRANE_DEMO=0 for an empty store that people sign up to. Securing the port (TLS, a firewall, a reverse proxy)
# is the job of whoever deploys it.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.9.14 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never PYTHONUNBUFFERED=1
WORKDIR /app

# dependencies first, so code changes don't reinstall them; the server only (no evaluation, baselines or test tools)
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY . .
RUN uv sync --frozen --no-dev \
 && useradd --system --uid 10001 --home /app remembrane \
 && mkdir -p /state /app/results /app/data \
 && chown -R remembrane /state /app/results /app/data

USER remembrane
ENV PATH="/app/.venv/bin:$PATH" \
    REMEMBRANE_HOST=0.0.0.0 \
    REMEMBRANE_PORT=8790 \
    REMEMBRANE_DEMO=1 \
    REMEMBRANE_STATE_DIR=/state
VOLUME /state
EXPOSE 8790
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8790/api/health', timeout=4)"
CMD ["python", "-m", "remembrane.portal"]
