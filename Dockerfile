# Slim runtime image for the monitor. No browser — the monitor talks plain HTTP,
# and in-container BankID login uses the terminal QR (`login`).
FROM ghcr.io/astral-sh/uv:python3.14-bookworm-slim

LABEL org.opencontainers.image.title="slotsnipe" \
      org.opencontainers.image.description="Monitor & reserve Swedish driving-test slots on Trafikverket, with ntfy push alerts."

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    SLOTSNIPE_CONFIG=/app/config.yaml \
    SLOTSNIPE_SESSION_FILE=/data/session.json

# 1) Dependencies only — this layer is cached until pyproject.toml / uv.lock change.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

# 2) The package — only this (small) layer rebuilds when the code changes.
COPY slotsnipe ./slotsnipe
RUN uv sync --frozen --no-dev

VOLUME ["/data"]
ENTRYPOINT ["slotsnipe"]
CMD ["run"]
