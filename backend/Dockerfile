FROM ghcr.io/astral-sh/uv:0.13.7-python3.13-trixie-slim AS builder
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0
WORKDIR /app/backend
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY . .
RUN uv sync --locked --no-dev

FROM python:3.13-slim-trixie
RUN useradd --create-home sahut && install -d -o sahut /models
WORKDIR /app/backend
COPY --from=builder /app/backend ./
ENV PATH=/app/backend/.venv/bin:$PATH HF_HOME=/models PYTHONUNBUFFERED=1
USER sahut
EXPOSE 8000
# Satu proses: rate limit dan koneksi WebSocket disimpan di memori. Log bawaan
# Uvicorn dimatikan karena memuat alamat IP (NF-19).
CMD ["uvicorn", "sahut.api.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--log-level", "warning", "--ws-max-size", "4096"]
